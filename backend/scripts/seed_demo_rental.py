#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/seed_demo_rental.py -- the English business model behind `demo-ux`.

Northfield Rentals, an invented construction-equipment hire company in Berlin: a
fleet of machines that go out on a booking, come back (or do not), need a safety
inspection, and get damaged. seed_demo_ux.py builds on this module and adds the
pages the manual's pictures are taken from (T2369: they are English, so the data
is too). Nothing here is a real company, person, maker or machine; the addresses
are public places, so that the map and the route have real roads to work with.

The model itself comes from the Polish sales demo seed_demo_rental.py (T828 S3),
which stays as it is: its tenant is shown to Polish customers. The unit of work is
an OBJECT whose availability is a RANGE, which is why the timeline is the main
screen.

Not run on its own: seed_demo_ux.py calls main(cfg, extend).
"""

import os
import sys
# T1807: the repo root, derived from THIS file. It used to be the literal
# "/path/to/edablo", which is the development machine -- a directory that
# does NOT exist on the production host since the T1628 split, and production is
# where the demo tenants' data actually lives. A seed that cannot run where the
# data is cannot fix anything.
sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.realpath(__file__)))))
# The sibling kit is resolved from THIS file, not from an absolute main-tree
# path: a seed run out of a worktree must use that worktree's kit.
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

from demo_seed_kit import (  # noqa: E402
    D, ensure_tenant, tables_by_name, ensure_table, seed_rows,
    fk, NUM, SEL, LINK, TEXT, LTEXT, MONEY, BOOL, DATE, EMAIL, PHONE,
    page, data_widget, stat_widget, cond, RULES_ZERO_GOOD,
    RULES_NEUTRAL, sidebar_files, write_configs, write_invite, finish, TODAY_TOKEN,
    record_layout, write_record_layouts, RL_DEFAULT_ID,
    record_form, write_record_forms, FM_DEFAULT_ID,
    fill_stat_lists, add_related_lists,
)

KATEGORIA = (("Earthmoving", "brown"), ("Lifts", "orange"), ("Compactors", "yellow"),
             ("Scaffolding", "blue"), ("Tools", "green"), ("Site power", "red"))
STAN_SPRZETU = (("Available", "green"), ("Rented", "blue"), ("In service", "orange"),
                ("Retired", "gray"))
STATUS_REZ = (("Requested", "gray"), ("Confirmed", "blue"), ("Handed over", "orange"),
              ("Returned", "green"), ("Cancelled", "red"))


def main(cfg, extend):
    """`extend(ctx)` runs after every table, row, layout, form and page below exists
    and BEFORE anything is written, so it can add to PG/PAGES/SECTIONS/LAYOUTS/FORMS
    in place and the one write at the end carries both halves."""
    app_id, users_tid, ufmap, owner_row = ensure_tenant(cfg)

    print("tables:")
    by = tables_by_name(app_id)

    t_pra, f_pra, _ = ensure_table(app_id, by, "Employees", "Full name", [
        ("Phone", PHONE), ("Email", EMAIL),
        ("Job", SEL(("Yard keeper", "blue"), ("Adviser", "green"), ("Mechanic", "orange"),
                     ("Manager", "purple"))),
        ("Yard", SEL(("North yard", "blue"), ("South yard", "cyan"))),
        ("Active", BOOL)])

    t_kli, f_kli, _ = ensure_table(app_id, by, "Customers", "Name", [
        ("Type", SEL(("Construction company", "blue"), ("Installer", "cyan"),
                    ("Private person", "green"), ("Public sector", "purple"))),
        ("Contact person", TEXT), ("Phone", PHONE), ("Email", EMAIL),
        ("City", TEXT), ("VAT number", TEXT),
        ("Credit limit [€]", MONEY),
        ("Status", SEL(("Active", "green"), ("Blocked", "red")))])

    t_spr, f_spr, _ = ensure_table(app_id, by, "Equipment", "Inventory number", [
        ("Name", TEXT), ("Category", SEL(*KATEGORIA)),
        ("Maker", TEXT), ("Model", TEXT), ("Year built", NUM(0)),
        ("Daily rate [€]", MONEY), ("Deposit [€]", MONEY),
        ("Replacement value [€]", MONEY),
        ("Needs inspection", BOOL), ("Inspection valid until", DATE),
        ("Yard", SEL(("North yard", "blue"), ("South yard", "cyan"))),
        ("State", SEL(*STAN_SPRZETU))])

    t_rez, f_rez, _ = ensure_table(app_id, by, "Bookings", "Number", [
        ("Customer", LINK(t_kli)), ("Equipment", LINK(t_spr)),
        ("From", DATE), ("To", DATE),
        ("Status", SEL(*STATUS_REZ)),
        ("Daily rate [€]", MONEY), ("Days", NUM(0)),
        ("Value [€]", MONEY),
        ("Transport", SEL(("Customer collects", "gray"), ("Delivery", "blue"), ("Delivery and pickup", "purple"))),
        ("Adviser", LINK(t_pra)), ("Notes", LTEXT)])

    t_wyd, f_wyd, _ = ensure_table(app_id, by, "Handovers", "Document", [
        ("Booking", LINK(t_rez)), ("Equipment", LINK(t_spr)), ("Customer", LINK(t_kli)),
        ("Handed over on", DATE), ("Return due", DATE), ("Returned on", DATE),
        ("Hours at handover", NUM(1)), ("Hours at return", NUM(1)),
        ("Condition on return", SEL(("No remarks", "green"), ("Minor damage", "orange"),
                                  ("Serious damage", "red"), ("Not returned", "gray"))),
        ("Handed over by", LINK(t_pra))])

    t_usz, f_usz, _ = ensure_table(app_id, by, "Damage and service", "Report", [
        ("Equipment", LINK(t_spr)), ("Handover", LINK(t_wyd)),
        ("Kind", SEL(("Damage by customer", "red"), ("Wear and tear", "orange"),
                       ("Regular check", "blue"), ("Warranty repair", "green"))),
        ("Reported on", DATE), ("Repair due", DATE),
        ("Cost [€]", MONEY), ("Charge the customer", BOOL),
        ("Status", SEL(("New", "gray"), ("In repair", "orange"), ("Repaired", "green"))),
        ("Description", LTEXT)])

    t_prz, f_prz, _ = ensure_table(app_id, by, "Safety inspections", "Inspection", [
        ("Equipment", LINK(t_spr)), ("Planned date", DATE), ("Done on", DATE),
        ("Inspector", SEL(("Inspector A", "blue"), ("Inspector B", "cyan"))),
        ("Cost [€]", MONEY),
        ("Status", SEL(("Planned", "blue"), ("Done", "green"),
                       ("Overdue", "red"))),
        ("Notes", LTEXT)])

    t_fak, f_fak, _ = ensure_table(app_id, by, "Invoices", "Number", [
        ("Customer", LINK(t_kli)), ("Booking", LINK(t_rez)),
        ("Issued on", DATE), ("Payment due", DATE),
        ("Net [€]", MONEY), ("Gross [€]", MONEY),
        ("Status", SEL(("Issued", "blue"), ("Paid", "green"), ("Overdue", "red")))])

    print("rows:")
    pra = seed_rows(t_pra, "Employees", "Full name", [
        {"Full name": "Thomas Reed", "Phone": "+49 30 23125 001", "Email": "t.reed@northfield.example",
         "Job": "Manager", "Yard": "North yard", "Active": True},
        {"Full name": "Paul Harris", "Phone": "+49 30 23125 002", "Email": "p.harris@northfield.example",
         "Job": "Yard keeper", "Yard": "North yard", "Active": True},
        {"Full name": "Emma Clarke", "Phone": "+49 30 23125 003", "Email": "e.clarke@northfield.example",
         "Job": "Adviser", "Yard": "North yard", "Active": True},
        {"Full name": "Ryan Brooks", "Phone": "+49 30 23125 004", "Email": "r.brooks@northfield.example",
         "Job": "Mechanic", "Yard": "South yard", "Active": True},
        {"Full name": "Anna Lewis", "Phone": "+49 30 23125 005", "Email": "a.lewis@northfield.example",
         "Job": "Adviser", "Yard": "South yard", "Active": True},
    ])
    PR = lambda n: [pra[n]]

    kli = seed_rows(t_kli, "Customers", "Name", [
        {"Name": "Oakline Builders", "Type": "Construction company", "Contact person": "Mark Carver",
         "Phone": "+49 30 23125 006", "Email": "office@oakline.example", "City": "Berlin",
         "VAT number": "DE000000000", "Credit limit [€]": 80000, "Status": "Active"},
        {"Name": "Blue Pipe Installations", "Type": "Installer", "Contact person": "John Hillman",
         "Phone": "+49 30 23125 007", "Email": "hello@bluepipe.example", "City": "Teltow",
         "VAT number": "DE000000000", "Credit limit [€]": 45000, "Status": "Active"},
        {"Name": "Greenfield Council", "Type": "Public sector", "Contact person": "Beth Newman",
         "Phone": "+49 30 23125 008", "Email": "projects@greenfield.example", "City": "Bernau",
         "VAT number": "DE000000000", "Credit limit [€]": 120000, "Status": "Active"},
        {"Name": "Adams Homes", "Type": "Construction company", "Contact person": "Peter Adams",
         "Phone": "+49 30 23125 009", "Email": "p.adams@adamshomes.example", "City": "Oranienburg",
         "VAT number": "DE000000000", "Credit limit [€]": 30000, "Status": "Active"},
        {"Name": "Chris Mason", "Type": "Private person", "Contact person": "Chris Mason",
         "Phone": "+49 30 23125 010", "Email": "chris.mason@mail.example", "City": "Falkensee",
         "VAT number": "", "Credit limit [€]": 5000, "Status": "Active"},
        {"Name": "Terra Groundworks", "Type": "Construction company", "Contact person": "Damian Cole",
         "Phone": "+49 30 23125 011", "Email": "d.cole@terra.example", "City": "Potsdam",
         "VAT number": "DE000000000", "Credit limit [€]": 20000, "Status": "Blocked"},
    ])
    KL = lambda n: [kli[n]]

    spr = seed_rows(t_spr, "Equipment", "Inventory number", [
        {"Inventory number": "EM-001", "Name": "Mini excavator 1.8 t", "Category": "Earthmoving",
         "Maker": "Terrano", "Model": "T18", "Year built": 2022,
         "Daily rate [€]": 420, "Deposit [€]": 3000, "Replacement value [€]": 168000,
         "Needs inspection": False, "Yard": "North yard", "State": "Rented"},
        {"Inventory number": "EM-002", "Name": "Mini excavator 3.5 t", "Category": "Earthmoving",
         "Maker": "Terrano", "Model": "T35", "Year built": 2021,
         "Daily rate [€]": 620, "Deposit [€]": 4000, "Replacement value [€]": 245000,
         "Needs inspection": False, "Yard": "North yard", "State": "Rented"},
        {"Inventory number": "EM-003", "Name": "Skid steer loader", "Category": "Earthmoving",
         "Maker": "Hillmark", "Model": "H45", "Year built": 2020,
         "Daily rate [€]": 550, "Deposit [€]": 4000, "Replacement value [€]": 190000,
         "Needs inspection": False, "Yard": "South yard", "State": "In service"},
        {"Inventory number": "LF-001", "Name": "Scissor lift 10 m", "Category": "Lifts",
         "Maker": "Liftwell", "Model": "S10", "Year built": 2019,
         "Daily rate [€]": 380, "Deposit [€]": 2500, "Replacement value [€]": 96000,
         "Needs inspection": True, "Inspection valid until": D(-6), "Yard": "North yard", "State": "Available"},
        {"Inventory number": "LF-002", "Name": "Boom lift 16 m", "Category": "Lifts",
         "Maker": "Liftwell", "Model": "B16", "Year built": 2021,
         "Daily rate [€]": 720, "Deposit [€]": 5000, "Replacement value [€]": 310000,
         "Needs inspection": True, "Inspection valid until": D(41), "Yard": "North yard", "State": "Rented"},
        {"Inventory number": "LF-003", "Name": "Mast lift 8 m", "Category": "Lifts",
         "Maker": "Upreach", "Model": "M8", "Year built": 2018,
         "Daily rate [€]": 240, "Deposit [€]": 1500, "Replacement value [€]": 52000,
         "Needs inspection": True, "Inspection valid until": D(-19), "Yard": "South yard", "State": "Available"},
        {"Inventory number": "CP-001", "Name": "Plate compactor 90 kg", "Category": "Compactors",
         "Maker": "Groundline", "Model": "P90", "Year built": 2022,
         "Daily rate [€]": 140, "Deposit [€]": 800, "Replacement value [€]": 21000,
         "Needs inspection": False, "Yard": "North yard", "State": "Rented"},
        {"Inventory number": "CP-002", "Name": "Tamping rammer", "Category": "Compactors",
         "Maker": "Groundline", "Model": "R65", "Year built": 2023,
         "Daily rate [€]": 110, "Deposit [€]": 600, "Replacement value [€]": 14500,
         "Needs inspection": False, "Yard": "North yard", "State": "Available"},
        {"Inventory number": "SC-001", "Name": "Facade scaffolding 100 m²", "Category": "Scaffolding",
         "Maker": "Scaffold One", "Model": "F100", "Year built": 2019,
         "Daily rate [€]": 95, "Deposit [€]": 2000, "Replacement value [€]": 38000,
         "Needs inspection": False, "Yard": "South yard", "State": "Rented"},
        {"Inventory number": "PW-001", "Name": "Generator 15 kVA", "Category": "Site power",
         "Maker": "Voltara", "Model": "G15", "Year built": 2020,
         "Daily rate [€]": 260, "Deposit [€]": 1500, "Replacement value [€]": 42000,
         "Needs inspection": False, "Yard": "North yard", "State": "Available"},
        {"Inventory number": "PW-002", "Name": "Site dehumidifier", "Category": "Site power",
         "Maker": "Voltara", "Model": "D175", "Year built": 2021,
         "Daily rate [€]": 85, "Deposit [€]": 500, "Replacement value [€]": 7800,
         "Needs inspection": False, "Yard": "South yard", "State": "Available"},
        {"Inventory number": "TL-001", "Name": "Demolition hammer 30 kg", "Category": "Tools",
         "Maker": "Stonebit", "Model": "H30", "Year built": 2022,
         "Daily rate [€]": 180, "Deposit [€]": 900, "Replacement value [€]": 19500,
         "Needs inspection": False, "Yard": "North yard", "State": "Retired"},
    ])
    SP = lambda n: [spr[n]]

    rez = seed_rows(t_rez, "Bookings", "Number", [
        {"Number": "BK-2026-0301", "Customer": KL("Oakline Builders"), "Equipment": SP("EM-001"),
         "From": D(-6), "To": D(2), "Status": "Handed over", "Daily rate [€]": 420, "Days": 8,
         "Value [€]": 3360, "Transport": "Delivery and pickup", "Adviser": PR("Emma Clarke"),
         "Notes": "Trench for a service connection, wet ground."},
        {"Number": "BK-2026-0302", "Customer": KL("Blue Pipe Installations"), "Equipment": SP("EM-002"),
         "From": D(-3), "To": D(4), "Status": "Handed over", "Daily rate [€]": 620, "Days": 7,
         "Value [€]": 4340, "Transport": "Delivery", "Adviser": PR("Emma Clarke")},
        {"Number": "BK-2026-0303", "Customer": KL("Greenfield Council"), "Equipment": SP("LF-002"),
         "From": D(-9), "To": D(-2), "Status": "Handed over", "Daily rate [€]": 720, "Days": 7,
         "Value [€]": 5040, "Transport": "Delivery and pickup", "Adviser": PR("Anna Lewis"),
         "Notes": "Replacing street lamps on the market square."},
        {"Number": "BK-2026-0304", "Customer": KL("Adams Homes"), "Equipment": SP("CP-001"),
         "From": D(-2), "To": D(1), "Status": "Handed over", "Daily rate [€]": 140, "Days": 3,
         "Value [€]": 420, "Transport": "Customer collects", "Adviser": PR("Emma Clarke")},
        {"Number": "BK-2026-0305", "Customer": KL("Terra Groundworks"), "Equipment": SP("SC-001"),
         "From": D(-24), "To": D(-10), "Status": "Handed over", "Daily rate [€]": 95, "Days": 14,
         "Value [€]": 1330, "Transport": "Delivery", "Adviser": PR("Anna Lewis"),
         "Notes": "The customer does not answer the phone, the scaffolding is still on site."},
        {"Number": "BK-2026-0306", "Customer": KL("Oakline Builders"), "Equipment": SP("PW-001"),
         "From": D(3), "To": D(10), "Status": "Confirmed", "Daily rate [€]": 260, "Days": 7,
         "Value [€]": 1820, "Transport": "Delivery", "Adviser": PR("Emma Clarke")},
        {"Number": "BK-2026-0307", "Customer": KL("Greenfield Council"), "Equipment": SP("LF-001"),
         "From": D(5), "To": D(12), "Status": "Confirmed", "Daily rate [€]": 380, "Days": 7,
         "Value [€]": 2660, "Transport": "Delivery and pickup", "Adviser": PR("Anna Lewis"),
         "Notes": "NOTE: the safety inspection is overdue, do not hand over."},
        {"Number": "BK-2026-0308", "Customer": KL("Chris Mason"), "Equipment": SP("CP-002"),
         "From": D(1), "To": D(3), "Status": "Confirmed", "Daily rate [€]": 110, "Days": 2,
         "Value [€]": 220, "Transport": "Customer collects", "Adviser": PR("Emma Clarke")},
        {"Number": "BK-2026-0309", "Customer": KL("Adams Homes"), "Equipment": SP("PW-002"),
         "From": D(8), "To": D(15), "Status": "Requested", "Daily rate [€]": 85, "Days": 7,
         "Value [€]": 595, "Transport": "Customer collects", "Adviser": PR("Anna Lewis")},
        {"Number": "BK-2026-0310", "Customer": KL("Blue Pipe Installations"), "Equipment": SP("LF-003"),
         "From": D(14), "To": D(19), "Status": "Requested", "Daily rate [€]": 240, "Days": 5,
         "Value [€]": 1200, "Transport": "Delivery", "Adviser": PR("Emma Clarke")},
        {"Number": "BK-2026-0311", "Customer": KL("Oakline Builders"), "Equipment": SP("EM-003"),
         "From": D(-16), "To": D(-12), "Status": "Returned", "Daily rate [€]": 550, "Days": 4,
         "Value [€]": 2200, "Transport": "Delivery and pickup", "Adviser": PR("Emma Clarke")},
        {"Number": "BK-2026-0312", "Customer": KL("Terra Groundworks"), "Equipment": SP("TL-001"),
         "From": D(-30), "To": D(-27), "Status": "Cancelled", "Daily rate [€]": 180, "Days": 3,
         "Value [€]": 540, "Transport": "Customer collects", "Adviser": PR("Anna Lewis"),
         "Notes": "Customer blocked, credit limit exceeded."},
    ])
    RZ = lambda n: [rez[n]]

    seed_rows(t_wyd, "Handovers", "Document", [
        {"Document": "HO-2026-0401", "Booking": RZ("BK-2026-0301"), "Equipment": SP("EM-001"),
         "Customer": KL("Oakline Builders"), "Handed over on": D(-6), "Return due": D(2),
         "Hours at handover": 1284.5, "Handed over by": PR("Paul Harris")},
        {"Document": "HO-2026-0402", "Booking": RZ("BK-2026-0302"), "Equipment": SP("EM-002"),
         "Customer": KL("Blue Pipe Installations"), "Handed over on": D(-3), "Return due": D(4),
         "Hours at handover": 2611.0, "Handed over by": PR("Paul Harris")},
        {"Document": "HO-2026-0403", "Booking": RZ("BK-2026-0303"), "Equipment": SP("LF-002"),
         "Customer": KL("Greenfield Council"), "Handed over on": D(-9), "Return due": D(-2),
         "Hours at handover": 640.0, "Handed over by": PR("Ryan Brooks")},
        {"Document": "HO-2026-0404", "Booking": RZ("BK-2026-0304"), "Equipment": SP("CP-001"),
         "Customer": KL("Adams Homes"), "Handed over on": D(-2), "Return due": D(1),
         "Hours at handover": 388.5, "Handed over by": PR("Paul Harris")},
        {"Document": "HO-2026-0405", "Booking": RZ("BK-2026-0305"), "Equipment": SP("SC-001"),
         "Customer": KL("Terra Groundworks"), "Handed over on": D(-24), "Return due": D(-10),
         "Handed over by": PR("Ryan Brooks")},
        {"Document": "HO-2026-0406", "Booking": RZ("BK-2026-0311"), "Equipment": SP("EM-003"),
         "Customer": KL("Oakline Builders"), "Handed over on": D(-16), "Return due": D(-12),
         "Returned on": D(-12), "Hours at handover": 3902.0,
         "Hours at return": 3931.5, "Condition on return": "Serious damage",
         "Handed over by": PR("Paul Harris")},
        {"Document": "HO-2026-0407", "Booking": RZ("BK-2026-0301"), "Equipment": SP("CP-002"),
         "Customer": KL("Oakline Builders"), "Handed over on": D(-40), "Return due": D(-36),
         "Returned on": D(-35), "Hours at handover": 120.0,
         "Hours at return": 138.0, "Condition on return": "Minor damage",
         "Handed over by": PR("Paul Harris")},
        {"Document": "HO-2026-0408", "Booking": RZ("BK-2026-0303"), "Equipment": SP("PW-001"),
         "Customer": KL("Greenfield Council"), "Handed over on": D(-33), "Return due": D(-26),
         "Returned on": D(-26), "Condition on return": "No remarks", "Handed over by": PR("Ryan Brooks")},
        {"Document": "HO-2026-0409", "Booking": RZ("BK-2026-0302"), "Equipment": SP("PW-002"),
         "Customer": KL("Blue Pipe Installations"), "Handed over on": D(-20), "Return due": D(-13),
         "Returned on": D(-13), "Condition on return": "No remarks", "Handed over by": PR("Paul Harris")},
        {"Document": "HO-2026-0410", "Booking": RZ("BK-2026-0305"), "Equipment": SP("LF-003"),
         "Customer": KL("Terra Groundworks"), "Handed over on": D(-52), "Return due": D(-45),
         "Returned on": D(-44), "Condition on return": "No remarks", "Handed over by": PR("Ryan Brooks")},
    ])

    seed_rows(t_usz, "Damage and service", "Report", [
        {"Report": "SR-2026-0501", "Equipment": SP("EM-003"), "Kind": "Damage by customer",
         "Reported on": D(-12), "Repair due": D(3), "Cost [€]": 8600, "Charge the customer": True,
         "Status": "In repair", "Description": "Bucket mount torn off, cracked cylinder."},
        {"Report": "SR-2026-0502", "Equipment": SP("CP-002"), "Kind": "Wear and tear",
         "Reported on": D(-35), "Repair due": D(-31), "Cost [€]": 640, "Charge the customer": False,
         "Status": "Repaired", "Description": "Base plate and air filter replaced."},
        {"Report": "SR-2026-0503", "Equipment": SP("TL-001"), "Kind": "Wear and tear",
         "Reported on": D(-60), "Cost [€]": 12400, "Charge the customer": False,
         "Status": "New", "Description": "Not worth repairing, taken out of the fleet."},
        {"Report": "SR-2026-0504", "Equipment": SP("LF-001"), "Kind": "Regular check",
         "Reported on": D(-8), "Repair due": D(1), "Cost [€]": 1250, "Charge the customer": False,
         "Status": "In repair", "Description": "Check before the safety inspection."},
        {"Report": "SR-2026-0505", "Equipment": SP("EM-001"), "Kind": "Warranty repair",
         "Reported on": D(-46), "Repair due": D(-42), "Cost [€]": 0, "Charge the customer": False,
         "Status": "Repaired", "Description": "Pressure sensor replaced under warranty."},
        {"Report": "SR-2026-0506", "Equipment": SP("SC-001"), "Kind": "Damage by customer",
         "Reported on": D(-4), "Repair due": D(9), "Cost [€]": 2100, "Charge the customer": True,
         "Status": "New", "Description": "Decks and braces missing after the return from site."},
    ])

    seed_rows(t_prz, "Safety inspections", "Inspection", [
        {"Inspection": "IN-2026-0601", "Equipment": SP("LF-001"), "Planned date": D(-6),
         "Inspector": "Inspector A", "Cost [€]": 950, "Status": "Overdue",
         "Notes": "Past its date, the lift must not be handed over."},
        {"Inspection": "IN-2026-0602", "Equipment": SP("LF-003"), "Planned date": D(-19),
         "Inspector": "Inspector B", "Cost [€]": 780, "Status": "Overdue",
         "Notes": "Inspection requested, waiting for a date."},
        {"Inspection": "IN-2026-0603", "Equipment": SP("LF-002"), "Planned date": D(41),
         "Inspector": "Inspector A", "Cost [€]": 1200, "Status": "Planned"},
        {"Inspection": "IN-2026-0604", "Equipment": SP("LF-001"), "Planned date": D(-372),
         "Done on": D(-370), "Inspector": "Inspector A", "Cost [€]": 900,
         "Status": "Done"},
        {"Inspection": "IN-2026-0605", "Equipment": SP("LF-002"), "Planned date": D(-324),
         "Done on": D(-324), "Inspector": "Inspector A", "Cost [€]": 1150,
         "Status": "Done"},
        {"Inspection": "IN-2026-0606", "Equipment": SP("LF-003"), "Planned date": D(-385),
         "Done on": D(-383), "Inspector": "Inspector B", "Cost [€]": 760,
         "Status": "Done"},
        {"Inspection": "IN-2026-0607", "Equipment": SP("LF-002"), "Planned date": D(12),
         "Inspector": "Inspector A", "Cost [€]": 1200, "Status": "Planned",
         "Notes": "Extra inspection after a cylinder was replaced."},
        {"Inspection": "IN-2026-0608", "Equipment": SP("LF-001"), "Planned date": D(6),
         "Inspector": "Inspector A", "Cost [€]": 950, "Status": "Planned",
         "Notes": "New date after the missed one."},
    ])

    seed_rows(t_fak, "Invoices", "Number", [
        {"Number": "INV/2026/0701", "Customer": KL("Oakline Builders"), "Booking": RZ("BK-2026-0311"),
         "Issued on": D(-12), "Payment due": D(2), "Net [€]": 2200,
         "Gross [€]": 2618, "Status": "Issued"},
        {"Number": "INV/2026/0702", "Customer": KL("Terra Groundworks"), "Booking": RZ("BK-2026-0305"),
         "Issued on": D(-24), "Payment due": D(-10), "Net [€]": 1330,
         "Gross [€]": 1582.7, "Status": "Overdue"},
        {"Number": "INV/2026/0703", "Customer": KL("Greenfield Council"), "Booking": RZ("BK-2026-0303"),
         "Issued on": D(-2), "Payment due": D(19), "Net [€]": 5040,
         "Gross [€]": 5997.6, "Status": "Issued"},
        {"Number": "INV/2026/0704", "Customer": KL("Blue Pipe Installations"), "Booking": RZ("BK-2026-0302"),
         "Issued on": D(-20), "Payment due": D(-6), "Net [€]": 595,
         "Gross [€]": 708.05, "Status": "Overdue"},
        {"Number": "INV/2026/0705", "Customer": KL("Adams Homes"), "Booking": RZ("BK-2026-0304"),
         "Issued on": D(-33), "Payment due": D(-19), "Net [€]": 420,
         "Gross [€]": 499.8, "Status": "Paid"},
        {"Number": "INV/2026/0706", "Customer": KL("Oakline Builders"), "Booking": RZ("BK-2026-0301"),
         "Issued on": D(-40), "Payment due": D(-26), "Net [€]": 3360,
         "Gross [€]": 3998.4, "Status": "Paid"},
        {"Number": "INV/2026/0707", "Customer": KL("Greenfield Council"), "Booking": RZ("BK-2026-0307"),
         "Issued on": D(-53), "Payment due": D(-39), "Net [€]": 1820,
         "Gross [€]": 2165.8, "Status": "Paid"},
        {"Number": "INV/2026/0708", "Customer": KL("Chris Mason"), "Booking": RZ("BK-2026-0308"),
         "Issued on": D(-6), "Payment due": D(8), "Net [€]": 220,
         "Gross [€]": 261.8, "Status": "Issued"},
    ])

    # ---- record layouts -------------------------------------------------
    # T1807: what a row or a card OPENS. Five tables: Rezerwacje (timeline + kanban + table), Przeglady UDT
    # (calendar + table) and the three entities the other screens open --
    # Sprzet, Wydania i zwroty, Klienci.
    # Without these files the click resolves to nothing; without the pin on
    # the widget below, the widget never looks for them.
    print("record layouts:")
    LAYOUTS = {
        t_rez: record_layout(t_rez, f_rez, [
            ("Booking", [("Number", 8), ("Status", 8), ("Transport", 8),
                            ("Customer", 12), ("Equipment", 12),
                            ("From", 8), ("To", 8), ("Days", 8)]),
            ("Billing", [("Daily rate [€]", 8), ("Value [€]", 8),
                             ("Adviser", 8), ("Notes", 24, 8)]),
        ]),
        t_prz: record_layout(t_prz, f_prz, [
            ("Safety inspection", [("Inspection", 8), ("Status", 8), ("Inspector", 8),
                              ("Equipment", 12), ("Cost [€]", 12),
                              ("Planned date", 12), ("Done on", 12)]),
            ("Notes", [("Notes", 24, 8)]),
        ]),
        t_spr: record_layout(t_spr, f_spr, [
            ("Equipment", [("Inventory number", 8), ("Category", 8), ("State", 8),
                        ("Name", 12), ("Maker", 6), ("Model", 6),
                        ("Year built", 8), ("Yard", 8)]),
            ("Rates and inspection", [("Daily rate [€]", 8), ("Deposit [€]", 8),
                              ("Replacement value [€]", 8),
                              ("Needs inspection", 12), ("Inspection valid until", 12)]),
        ]),
        t_wyd: record_layout(t_wyd, f_wyd, [
            ("Document", [("Document", 8), ("Condition on return", 8), ("Handed over by", 8),
                          ("Booking", 8), ("Equipment", 8), ("Customer", 8)]),
            ("Dates and meters", [("Handed over on", 8), ("Return due", 8),
                                    ("Returned on", 8),
                                    ("Hours at handover", 12),
                                    ("Hours at return", 12)]),
        ]),
        t_kli: record_layout(t_kli, f_kli, [
            ("Customer", [("Name", 12), ("Type", 6), ("Status", 6),
                        ("VAT number", 8), ("City", 8), ("Credit limit [€]", 8)]),
            ("Contact", [("Contact person", 8), ("Phone", 8), ("Email", 8)]),
        ]),
    }

    # ---- pages ----------------------------------------------------------
    print("pages:")
    PG = {}
    PG["pg_wyn001"] = page("pg_wyn001", [
        stat_widget(0, 0, t_spr, "Equipment out on rent", "State: Rented",
                    [cond(f_spr["State"], "SingleSelect", "equal", "Rented", "State")],
                    RULES_NEUTRAL),
        stat_widget(6, 0, t_wyd, "Overdue returns", "Return date passed, nothing came back",
                    [cond(f_wyd["Return due"], "Date", "date_is_before", TODAY_TOKEN, "Return due"),
                     cond(f_wyd["Condition on return"], "SingleSelect", "empty", "", "Condition on return")],
                    RULES_ZERO_GOOD),
        stat_widget(12, 0, t_spr, "Overdue inspections", "Inspection valid until < today",
                    [cond(f_spr["Inspection valid until"], "Date", "date_is_before", TODAY_TOKEN, "Inspection valid until")],
                    RULES_ZERO_GOOD),
        stat_widget(18, 0, t_spr, "Equipment in service", "State: In service",
                    [cond(f_spr["State"], "SingleSelect", "equal", "In service", "State")],
                    RULES_ZERO_GOOD),
        data_widget(0, 6, 24, 22, t_wyd, "table", {},
                    visible_fields=[fk(f_wyd, "Document"), fk(f_wyd, "Equipment"), fk(f_wyd, "Customer"),
                                    fk(f_wyd, "Handed over on"), fk(f_wyd, "Return due"),
                                    fk(f_wyd, "Returned on"), fk(f_wyd, "Condition on return")],
                    sort=[{"id": fk(f_wyd, "Return due"), "desc": False}],
                    name="Handovers", record_layout_id=RL_DEFAULT_ID),
    ])
    # The signature screen of this model, and the reason it is a TIMELINE and not
    # a calendar: a booking is a RANGE, and the failure mode is two ranges
    # overlapping on one machine. A month grid puts every booking on its start
    # day (the Calendar renderer reads `dateFieldId` and nothing else -- it has no
    # end-date support, checked in widgets/Calendar/index.jsx), so a double
    # booking looks exactly like two unrelated events. Swimlanes by machine make
    # it a picture of the fleet: one row per unit, bars where it is occupied,
    # gaps where it earns nothing.
    PG["pg_wyn002"] = page("pg_wyn002", [
        data_widget(0, 0, 24, 32, t_rez, "timeline",
                    {"startFieldId": fk(f_rez, "From"), "endFieldId": fk(f_rez, "To"),
                     "groupFieldId": fk(f_rez, "Equipment"), "labelFieldId": fk(f_rez, "Customer"),
                     "zoom": "week", "rowHeight": "M", "allowOpenRecord": True,
                     "colorRules": {"backgroundField": fk(f_rez, "Status"),
                                    "backgroundFieldLabel": "Status"}},
                    name="Fleet timeline", record_layout_id=RL_DEFAULT_ID),
    ])
    PG["pg_wyn003"] = page("pg_wyn003", [
        data_widget(0, 0, 24, 30, t_rez, "kanban",
                    {"stackFieldId": fk(f_rez, "Status"), "showUncategorized": False,
                     "cardSize": "S", "autoHeight": True,
                     "lines": [
                         {"size": "main", "fields": [{"fieldId": fk(f_rez, "Number")}], "visibility": "always"},
                         {"size": "small", "fields": [{"fieldId": fk(f_rez, "Equipment")}], "visibility": "always"},
                         {"size": "small", "fields": [{"fieldId": fk(f_rez, "From")},
                                                      {"fieldId": fk(f_rez, "To")}], "visibility": "always"},
                     ]},
                    name="Booking board", record_layout_id=RL_DEFAULT_ID),
    ])
    PG["pg_wyn004"] = page("pg_wyn004", [
        data_widget(0, 0, 24, 28, t_spr, "table", {},
                    visible_fields=[fk(f_spr, "Inventory number"), fk(f_spr, "Name"),
                                    fk(f_spr, "Category"), fk(f_spr, "Maker"), fk(f_spr, "Model"),
                                    fk(f_spr, "Daily rate [€]"), fk(f_spr, "Deposit [€]"),
                                    fk(f_spr, "Needs inspection"), fk(f_spr, "Inspection valid until"),
                                    fk(f_spr, "Yard"), fk(f_spr, "State")],
                    group=[{"fieldId": fk(f_spr, "Category"), "desc": False}],
                    sort=[{"id": fk(f_spr, "Inventory number"), "desc": False}],
                    name="Fleet", record_layout_id=RL_DEFAULT_ID),
    ])
    PG["pg_wyn005"] = page("pg_wyn005", [
        data_widget(0, 0, 24, 26, t_rez, "table", {},
                    visible_fields=[fk(f_rez, "Number"), fk(f_rez, "Customer"), fk(f_rez, "Equipment"),
                                    fk(f_rez, "From"), fk(f_rez, "To"), fk(f_rez, "Days"),
                                    fk(f_rez, "Value [€]"), fk(f_rez, "Transport"),
                                    fk(f_rez, "Adviser"), fk(f_rez, "Status")],
                    group=[{"fieldId": fk(f_rez, "Status"), "desc": False}],
                    sort=[{"id": fk(f_rez, "From"), "desc": False}],
                    name="Bookings", record_layout_id=RL_DEFAULT_ID, create_form_id=FM_DEFAULT_ID),
    ])
    PG["pg_wyn006"] = page("pg_wyn006", [
        data_widget(0, 0, 24, 26, t_usz, "table", {},
                    visible_fields=[fk(f_usz, "Report"), fk(f_usz, "Equipment"), fk(f_usz, "Kind"),
                                    fk(f_usz, "Reported on"), fk(f_usz, "Repair due"),
                                    fk(f_usz, "Cost [€]"), fk(f_usz, "Charge the customer"),
                                    fk(f_usz, "Status")],
                    group=[{"fieldId": fk(f_usz, "Status"), "desc": False}],
                    sort=[{"id": fk(f_usz, "Reported on"), "desc": True}],
                    name="Damage and service"),
    ])
    PG["pg_wyn007"] = page("pg_wyn007", [
        data_widget(0, 0, 24, 26, t_prz, "calendar",
                    {"dateFieldId": fk(f_prz, "Planned date"), "dateFieldLabel": "Planned date",
                     "titleFieldId": fk(f_prz, "Inspection"), "titleFieldLabel": "Inspection",
                     "eventSize": "M", "size": "auto",
                     "colorRules": {"backgroundField": fk(f_prz, "Status"),
                                    "backgroundFieldLabel": "Status"}},
                    name="Inspection calendar", record_layout_id=RL_DEFAULT_ID),
        data_widget(0, 26, 24, 24, t_prz, "table", {},
                    visible_fields=[fk(f_prz, "Inspection"), fk(f_prz, "Equipment"),
                                    fk(f_prz, "Planned date"), fk(f_prz, "Done on"),
                                    fk(f_prz, "Inspector"), fk(f_prz, "Cost [€]"), fk(f_prz, "Status")],
                    group=[{"fieldId": fk(f_prz, "Status"), "desc": False}],
                    sort=[{"id": fk(f_prz, "Planned date"), "desc": False}],
                    name="Safety inspections", record_layout_id=RL_DEFAULT_ID),
    ])
    PG["pg_wyn008"] = page("pg_wyn008", [
        data_widget(0, 0, 24, 26, t_fak, "table", {},
                    visible_fields=[fk(f_fak, "Number"), fk(f_fak, "Customer"), fk(f_fak, "Booking"),
                                    fk(f_fak, "Issued on"), fk(f_fak, "Payment due"),
                                    fk(f_fak, "Net [€]"), fk(f_fak, "Gross [€]"), fk(f_fak, "Status")],
                    group=[{"fieldId": fk(f_fak, "Status"), "desc": False}],
                    sort=[{"id": fk(f_fak, "Payment due"), "desc": False}],
                    name="Invoices"),
    ])
    PG["pg_wyn009"] = page("pg_wyn009", [
        data_widget(0, 0, 24, 24, t_kli, "table", {},
                    visible_fields=[fk(f_kli, "Name"), fk(f_kli, "Type"), fk(f_kli, "Contact person"),
                                    fk(f_kli, "Phone"), fk(f_kli, "City"),
                                    fk(f_kli, "Credit limit [€]"), fk(f_kli, "Status")],
                    group=[{"fieldId": fk(f_kli, "Type"), "desc": False}],
                    name="Customers", record_layout_id=RL_DEFAULT_ID),
    ])
    PG["pg_wyn00a"] = page("pg_wyn00a", [
        data_widget(0, 0, 24, 24, t_pra, "table", {},
                    visible_fields=[fk(f_pra, "Full name"), fk(f_pra, "Job"),
                                    fk(f_pra, "Yard"), fk(f_pra, "Phone"), fk(f_pra, "Active")],
                    group=[{"fieldId": fk(f_pra, "Yard"), "desc": False}],
                    name="Employees"),
    ])

    PAGES = {
        "dashboard":     ("pg_wyn001", "Dashboard",               "LayoutDashboard"),
        "timeline":  ("pg_wyn002", "Fleet timeline",      "GanttChart"),
        "board":    ("pg_wyn003", "Booking board",   "KanbanSquare"),
        "fleet":      ("pg_wyn004", "Fleet",                "Truck"),
        "bookings": ("pg_wyn005", "Bookings",           "CalendarClock"),
        "service":("pg_wyn006", "Damage and service", "Wrench"),
        "inspections":        ("pg_wyn007", "Safety inspections",        "ShieldCheck"),
        "invoices":    ("pg_wyn008", "Invoices",              "Receipt"),
        "customers":    ("pg_wyn009", "Customers",              "Building2"),
        "employees": ("pg_wyn00a", "Employees",           "HardHat"),
    }
    SECTIONS = [
        ("start",   "Start",    "Home",         ["dashboard"]),
        ("rental", "Rental",  "GanttChart",   ["timeline", "board", "bookings"]),
        ("fleet",   "Fleet",    "Truck",        ["fleet", "service", "inspections"]),
        ("finance", "Finance",  "Receipt",      ["invoices", "customers"]),
        ("team",  "Team",   "HardHat",      ["employees"]),
    ]

    # T1810: the one create form, on the table a user adds to (the maintainer 2026-09-25).
    # The pin is `create_form_id=` on the widget above; the file is this.
    FORMS = {
        t_rez: record_form(t_rez, f_rez, [
            ("Booking", [("Number", 8), ("Status", 8), ("Transport", 8),
                            ("Customer", 12), ("Equipment", 12),
                            ("From", 8), ("To", 8), ("Adviser", 8),
                            ("Daily rate [€]", 12), ("Days", 12)]),
            ("Notes", [("Notes", 24, 8)]),
        ], "New booking", required=("Number", "Customer", "Equipment", "From", "To")),
    }
    extend(dict(cfg=cfg, app_id=app_id, users_tid=users_tid, ufmap=ufmap,
                    T=dict(pra=t_pra, kli=t_kli, spr=t_spr, rez=t_rez, wyd=t_wyd,
                           usz=t_usz, prz=t_prz, fak=t_fak),
                    F=dict(pra=f_pra, kli=f_kli, spr=f_spr, rez=f_rez, wyd=f_wyd,
                           usz=f_usz, prz=f_prz, fak=f_fak),
                    ROWS=dict(pra=pra, kli=kli, spr=spr, rez=rez),
                    PG=PG, PAGES=PAGES, SECTIONS=SECTIONS, LAYOUTS=LAYOUTS, FORMS=FORMS))
    # T1816 / T1817: both read the pages above; both refuse BEFORE anything is written.
    fill_stat_lists(PG)
    add_related_lists(LAYOUTS, PG, [(t_kli, t_rez, "Bookings")])
    write_record_layouts(cfg, LAYOUTS)
    write_record_forms(cfg, FORMS)
    write_configs(cfg, PG, sidebar_files(PAGES, SECTIONS, cfg.palette, cfg.sidebar_tone))
    write_invite(cfg, owner_row, users_tid, ufmap)
    finish(cfg)
    return 0

