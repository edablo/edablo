# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/seed_demo_ux_showcase.py -- T2350: what demo-ux still missed to
show EVERY widget type, view type and chart variant the panel ships.

Not a script of its own: seed_demo_ux.extend() calls add_showcase(ctx) as its last
step, before anything is written. It adds, on the same fictional rental company:
  * tables  Work orders, Work order parts (a self-linked BOM with operations),
            Dokumentacja (STEP / DXF / PNG attachments written by demo_cad_files)
  * pages   Produkcja (production tree: work list and simple view; table as a hierarchy
            with a progress bar column and row counts on the filter tabs),
            Raporty (stat tile chapters and all chart types and variants),
            Dokumentacja (files with previews)
  * cards   the work order: linked progress bar, linked production tree; the document
Which types exist is read from the frontend registries by
frontend/scripts/test_screenshot_coverage.cjs, not from this docstring.
"""
from demo_cad_files import bracket_dxf, bracket_step
from demo_seed_kit import (
    D, DATE, LINK, NUM, RL_DEFAULT_ID, RULES_NEUTRAL, SEL, TEXT,
    cond, data_widget, ensure_table, filters, fk, page, record_layout, stat_widget, wid,
)

FILE = {"type": "file"}
OP_STATUS = (("To do", "gray"), ("In progress", "orange"), ("Finished", "green"))
# (field, icon, hue): the order is the order of work; "<field> status" is its status
OPERATIONS = (("Laser cutting", "Zap", 7), ("Bending", "CornerDownRight", 8),
              ("Turning", "RotateCw", 3), ("Welding", "Flame", 10),
              ("Painting", "PaintRoller", 13), ("Assembly", "Wrench", 5))

ORDERS = [
    # (order, what, client, due in days, status)
    ("WO-2026-0101", "Ditching bucket 120 cm", "Oakline Builders", 6, "In production"),
    ("WO-2026-0102", "Fork transport bracket", "Greenfield Council", 14, "In production"),
    ("WO-2026-0103", "Aluminium ramps 3 m", "Adams Homes", -4, "Completed"),
]

# (order, number, name, parent, type, qty, progress, {operation: (who, status)})
T_, W_, G_ = "To do", "In progress", "Finished"
ELEMENTS = [
    (0, "DB-120", "Ditching bucket 120 cm", None, "Assembly unit", 1, 45, {"Assembly": ("Main hall", T_), "Painting": ("Paint shop", T_)}),
    (0, "DB-120-01", "Bucket body", "DB-120", "Assembly unit", 1, 60, {"Welding": ("Main hall", W_)}),
    (0, "DB-120-01-1", "Floor plate 12 mm", "DB-120-01", "Part", 1, 100, {"Laser cutting": ("Laser shop", G_), "Bending": ("Laser shop", G_)}),
    (0, "DB-120-01-2", "Left side 15 mm", "DB-120-01", "Part", 1, 100, {"Laser cutting": ("Laser shop", G_)}),
    (0, "DB-120-01-3", "Right side 15 mm", "DB-120-01", "Part", 1, 100, {"Laser cutting": ("Laser shop", G_)}),
    (0, "DB-120-01-4", "Cutting edge 20 mm", "DB-120-01", "Part", 1, 50, {"Laser cutting": ("Laser shop", W_)}),
    (0, "DB-120-02", "Quick coupler mount", "DB-120", "Assembly unit", 1, 30, {"Welding": ("Main hall", T_)}),
    (0, "DB-120-02-1", "Lug 25 mm", "DB-120-02", "Part", 4, 50, {"Laser cutting": ("Laser shop", G_)}),
    (0, "DB-120-02-2", "Pin Ø45", "DB-120-02", "Part", 2, 0, {"Turning": ("Turning shop", T_)}),
    (0, "DB-120-02-3", "Bushing Ø45/60", "DB-120-02", "Part", 4, 100, {"Turning": ("Turning shop", G_)}),
    (1, "FB-120", "Fork transport bracket", None, "Assembly unit", 2, 25, {"Painting": ("Paint shop", T_), "Assembly": ("Main hall", T_)}),
    (1, "FB-120-01", "Bracket FB-120", "FB-120", "Part", 4, 50, {"Laser cutting": ("Laser shop", G_), "Bending": ("Laser shop", T_)}),
    (1, "FB-120-02", "Tube 60x40x4", "FB-120", "Part", 2, 0, {"Welding": ("Main hall", T_)}),
    (1, "FB-120-03", "Cotter pin with cable", "FB-120", "Part", 4, 100, {"Turning": ("Turning shop", G_)}),
    (2, "RA-300", "Aluminium ramps 3 m", None, "Assembly unit", 2, 100, {"Welding": ("Main hall", G_), "Assembly": ("Main hall", G_)}),
    (2, "RA-300-01", "Main profile 3 m", "RA-300", "Part", 4, 100, {"Laser cutting": ("Laser shop", G_)}),
    (2, "RA-300-02", "Serrated rung", "RA-300", "Part", 18, 100, {"Laser cutting": ("Laser shop", G_)}),
]


def _rows(H, T, ctx):
    t_zle, t_ele, t_dok = T["zle"], T["ele"], T["dok"]
    kli = {r["Name"]: r["id"] for r in H.all_rows(ctx["T"]["kli"])}
    spr = {r["Inventory number"]: r["id"] for r in H.all_rows(ctx["T"]["spr"])}
    zle = H.add_missing(t_zle, "Work order", [
        {"Work order": nr, "Product": what, "Customer": [kli[client]], "Due date": D(due), "Status": st}
        for nr, what, client, due, st in ORDERS], "Work orders")
    items = []
    for o, nr, name, _parent, typ, qty, pct, ops in ELEMENTS:
        it = {"Number": nr, "Name": name, "Work order": [zle[ORDERS[o][0]]], "Type": typ,
              "Quantity": qty, "Progress [%]": pct,
              "State": "Finished" if pct == 100 else ("To do" if pct == 0 else "In progress")}
        for op, (who, st) in ops.items():
            it[op], it[op + " status"] = who, st
        items.append(it)
    ele = H.add_missing(t_ele, "Number", items, "Work order parts")
    H.patch_rows(t_ele, [(ele[nr], {"Parent": [ele[parent]]})
                         for _o, nr, _n, parent, *_rest in ELEMENTS if parent])

    step = H.upload_file("bracket-fb-120.step", bracket_step(), "application/step")
    dxf = H.upload_file("bracket-fb-120.dxf", bracket_dxf(), "application/dxf")
    photo = H.upload_file("EM-001.jpg", H.machine_photo("Mini excavator 1.8 t")[0], "image/jpeg")
    H.add_missing(t_dok, "Document", [
        {"Document": "Bracket FB-120: 3D model", "Kind": "3D model", "Version": "B", "Date": D(-12),
         "Files": [{"name": step, "visible_name": "bracket-fb-120.step"}]},
        {"Document": "Bracket FB-120: drawing", "Kind": "Drawing", "Version": "B", "Date": D(-12),
         "Files": [{"name": dxf, "visible_name": "bracket-fb-120.dxf"}]},
        {"Document": "Machine sheet EM-001", "Kind": "Machine sheet", "Version": "A", "Date": D(-40),
         "Equipment": [spr["EM-001"]], "Files": [{"name": photo, "visible_name": "EM-001.jpg"}]},
    ], "Documentation")


def _chart(x, y, w, h, tid, kind, title, xf, yagg=None, group=None, **more):
    """`xf`, `yagg`, `group` = (field id, label[, date bucket])."""
    cfg = {"tableId": str(tid), "chartType": kind, "orientation": "vertical", "stacking": "none",
           "legend": "bottom", "title": title, "titleMode": "visible", "headingSize": "sm",
           "align": "left", "print": True, "xLabelAngle": "45" if kind == "bar" and "month" not in xf else "auto",
           "x": {"fieldId": xf[0], "fieldLabel": xf[1], "sort": "x", "order": "asc",
                 "includeEmpty": False, "filter": None},
           "y": ({"agg": "sum", "fieldId": yagg[0], "fieldLabel": yagg[1], "label": yagg[1]} if yagg
                 else {"agg": "count", "fieldId": "", "fieldLabel": "", "label": ""}),
           "y2": None, "filters": filters(),
           "group": {"fieldId": group[0], "fieldLabel": group[1]} if group else None}
    if len(xf) > 2:
        cfg["x"]["dateBucket"] = xf[2]
    cfg.update(more)
    return {"id": wid(), "type": "chart", "x": x, "y": y, "w": w, "h": h, "config": cfg}


def _reports(ctx, T, f_ele):
    f_rez, f_spr, f_fak, f_usz = (ctx["F"][k] for k in ("rez", "spr", "fak", "usz"))
    t_rez, t_spr, t_fak, t_usz = (ctx["T"][k] for k in ("rez", "spr", "fak", "usz"))
    t_ele = T["ele"]
    month = (fk(f_fak, "Issued on"), "Issued on", "month")
    gross, net = (fk(f_fak, "Gross [€]"), "Gross [€]"), (fk(f_fak, "Net [€]"), "Net [€]")
    fst = (fk(f_fak, "Status"), "Status")
    cat, state = (fk(f_spr, "Category"), "Category"), (fk(f_spr, "State"), "State")
    branch = (fk(f_spr, "Yard"), "Yard")
    rst, trans = (fk(f_rez, "Status"), "Status"), (fk(f_rez, "Transport"), "Transport")
    est, zle = (fk(f_ele, "State"), "State"), (fk(f_ele, "Work order"), "Work order")

    def tile(x, title, desc, **more):
        s = stat_widget(x, 0, t_fak, title, desc, [], RULES_NEUTRAL, w=6, h=14)
        s["config"].update({"aggregation": "sum", "field": gross[0], "decimals": 0,
                            "dateField": month[0], "dateFieldUidt": "Date"})
        s["config"].update(more)
        return s

    plain = stat_widget(0, 0, t_rez, "Bookings", "All bookings", [], RULES_NEUTRAL, w=6, h=14)
    layout = [
        plain,
        tile(6, "Sales target", "Total of invoices against the target", goal={"enabled": True, "target": 500000}),
        tile(12, "Revenue: change", "Month over month",
             comparison={"enabled": True, "period": "month", "goodDirection": "up"}),
        tile(18, "Revenue: trend", "The last periods", sparkline={"enabled": True}),
    ]
    # three across; the order is the order of the "Chart type" list in the setup
    specs = [
        (t_spr, "bar", "Bar: grouped", cat, None, branch, {}),
        (t_spr, "bar", "Bar: stacked", cat, None, state, {"stacking": "standard"}),
        (t_spr, "bar", "Bar: 100%", cat, None, state, {"stacking": "100"}),
        (t_rez, "bar", "Bar: horizontal", trans, None, None, {"orientation": "horizontal"}),
        (t_fak, "line", "Line", month, gross, None, {}),
        (t_fak, "area", "Area", month, gross, fst, {"stacking": "standard"}),
        (t_fak, "pie", "Pie", fst, None, None, {}),
        (t_rez, "donut", "Donut", rst, None, None, {}),
        (t_fak, "scatter", "Scatter", month, net, fst, {}),
        (t_rez, "funnel", "Funnel", rst, None, None, {}),
        (t_fak, "bar", "Combined: bars and a line", month, gross, None,
         {"y2": {"agg": "count", "label": "Number of invoices"}, "y2Type": "line"}),
        (t_usz, "bar", "Repair cost by kind", (fk(f_usz, "Kind"), "Kind"),
         (fk(f_usz, "Cost [€]"), "Cost [€]"), None, {}),
    ]
    for i, (tid, kind, title, xf, yagg, grp, more) in enumerate(specs):
        layout.append(_chart(8 * (i % 3), 14 + 20 * (i // 3), 8, 20, tid, kind, title, xf, yagg, grp, **more))
    prog = {"legend": "bottom", "progress": {"label": "count", "roles": {"Finished": "done"}}}
    layout += [
        _chart(0, 94, 12, 14, t_ele, "progress", "Progress bar: all parts", est, **prog),
        _chart(12, 94, 12, 14, t_ele, "progress", "Progress bar: by work order", zle, None, est, **prog),
    ]
    pg = page("pg_ux_rap", layout)
    # the section's own header: what a "Section Header" is on a v3 page
    pg["views"][0]["sections"][0]["header"].update(
        {"visible": True, "title": "Reports", "description": "Invoices, fleet and workshop in charts"})
    return pg


def _operations(f_ele):
    return [{"id": "op_%d" % i, "label": name, "fieldId": fk(f_ele, name),
             "statusFieldId": fk(f_ele, name + " status"), "icon": icon, "hue": hue}
            for i, (name, icon, hue) in enumerate(OPERATIONS)]


def _prodtree_config(f_ele, view):
    return {"parentFieldId": fk(f_ele, "Parent"), "typeFieldId": fk(f_ele, "Type"),
            "assemblyValue": "Assembly unit", "labelFieldId": fk(f_ele, "Number"),
            "label2FieldId": fk(f_ele, "Name"), "projectFieldId": fk(f_ele, "Work order"),
            "doneValue": "Finished", "operations": _operations(f_ele), "defaultView": view,
            "defaultStatus": "all", "opMarker": "iconColor", "layout": "chart", "startDepth": 3,
            "clickToRecords": True, "recordLayoutId": RL_DEFAULT_ID}


def _tab(tid, label, icon, field_id, value):
    return {"id": tid, "label": label, "icon": icon,
            "filters": filters(cond(field_id, "SingleSelect", "equal", value, "State"))}


def _production(T, f_ele):
    t_ele = T["ele"]
    cols = [fk(f_ele, x) for x in ("Number", "Name", "Type", "Quantity", "Progress [%]", "State", "Work order")]
    tree = data_widget(0, 60, 24, 30, t_ele, "table", {
        "hierarchy": {"parentFieldId": fk(f_ele, "Parent"), "lead": "outline"},
        "fieldFormats": {fk(f_ele, "Progress [%]"): {"progressMode": "barValue"}},
    }, visible_fields=cols, name="Part structure", record_layout_id=RL_DEFAULT_ID)
    tabs = data_widget(0, 90, 24, 24, t_ele, "table", {
        "allTab": {"id": "all", "label": "All", "icon": "List"}, "defaultTabId": "all",
        "userTabs": [_tab("tab_todo", "To do", "Circle", f_ele["State"], "To do"),
                     _tab("tab_run", "In progress", "Play", f_ele["State"], "In progress"),
                     _tab("tab_done", "Finished", "Check", f_ele["State"], "Finished")],
        "showTabCounts": True, "filterPersistence": "reset", "userFilterButton": True,
        "allowUserSearch": True,
        "fieldFormats": {fk(f_ele, "Progress [%]"): {"progressMode": "bar"}},
    }, visible_fields=cols, name="Part list", record_layout_id=RL_DEFAULT_ID)
    return page("pg_ux_prod", [
        data_widget(0, 0, 24, 30, t_ele, "prodtree", _prodtree_config(f_ele, "work"), name="What can I work on"),
        data_widget(0, 30, 24, 30, t_ele, "prodtree", _prodtree_config(f_ele, "advanced"), name="Production tree"),
        tree, tabs])


def add_showcase(ctx, H):
    """`H` = the seed_demo_ux module: its helpers are reused, not copied."""
    from backend import recordlayout_schema as rls
    app_id, LAYOUTS = ctx["app_id"], ctx["LAYOUTS"]
    by = {t["name"]: t["id"] for t in H._br_j(f"/api/database/tables/database/{app_id}/")}

    print("T2350 showcase: schema")
    t_zle, f_zle, _ = ensure_table(app_id, by, "Work orders", "Work order", [
        ("Product", TEXT), ("Customer", LINK(ctx["T"]["kli"])), ("Due date", DATE),
        ("Status", SEL(("New", "gray"), ("In production", "orange"), ("Completed", "green")))])
    ops = [x for name, _i, _h in OPERATIONS for x in ((name, TEXT), (name + " status", SEL(*OP_STATUS)))]
    t_ele, f_ele, _ = ensure_table(app_id, by, "Work order parts", "Number", [
        ("Name", TEXT), ("Work order", LINK(t_zle)),
        ("Type", SEL(("Assembly unit", "blue"), ("Part", "gray"))),
        ("Quantity", NUM(0)), ("Progress [%]", NUM(0)), ("State", SEL(*OP_STATUS))])
    # apart from the literal list above: test_demo_layout_fields reads that one
    f_ele = H.ensure_fields(t_ele, [("Parent", dict(LINK(t_ele), has_related_field=False))] + ops)
    t_dok, f_dok, _ = ensure_table(app_id, by, "Documentation", "Document", [
        ("Kind", SEL(("3D model", "blue"), ("Drawing", "green"), ("Machine sheet", "orange"))),
        ("Version", TEXT), ("Date", DATE), ("Equipment", LINK(ctx["T"]["spr"])), ("Files", FILE)])
    T = dict(zle=t_zle, ele=t_ele, dok=t_dok)

    print("T2350 showcase: rows")
    _rows(H, T, ctx)

    print("T2350 showcase: record layouts")
    LAYOUTS[t_ele] = record_layout(t_ele, f_ele, [
        ("Part", [("Number", 8), ("Name", 16), ("Work order", 8), ("Type", 8), ("Parent", 8),
                     ("Quantity", 8), ("Progress [%]", 8), ("State", 8)]),
        ("Operations", [x for name, _i, _h in OPERATIONS for x in ((name, 12), (name + " status", 12))])])
    LAYOUTS[t_dok] = record_layout(t_dok, f_dok, [
        ("Document", [("Document", 12), ("Kind", 6), ("Version", 6), ("Date", 12), ("Equipment", 12)]),
        ("Files", [("Files", 24, 14)])])
    LAYOUTS[t_zle] = record_layout(t_zle, f_zle, [
        ("Work order", [("Work order", 8), ("Product", 16), ("Customer", 8), ("Due date", 8), ("Status", 8)])])
    back = H.link_field_to(t_zle, t_ele)
    est = (fk(f_ele, "State"), "State")
    bar = _chart(0, 0, 24, 10, t_ele, "progress", "Parts", est, legend="bottom",
                 progress={"label": "count", "roles": {"Finished": "done"}})["config"]
    for k in ("tableId", "filters"):
        bar.pop(k)
    LAYOUTS[t_zle]["layouts"][0]["sections"] += [
        H.card_section("sec_zle_prog", "Work order progress", "w_zle_prog", 10,
                       H.linked_widget(back, t_ele, "chart", "v_zle_prog", bar, "Progress")),
        H.card_section("sec_zle_tree", "Production tree", "w_zle_tree", 24,
                       H.linked_widget(back, t_ele, "prodtree", "v_zle_tree",
                                       _prodtree_config(f_ele, "simple"), "Operations")),
    ]
    for tid in T.values():
        errs = rls.validate_record_layouts(LAYOUTS[tid])
        if errs:
            raise SystemExit(f"T2350 layout {tid} invalid: {'; '.join(errs)}")

    print("T2350 showcase: pages")
    PG, PAGES, SECTIONS = ctx["PG"], ctx["PAGES"], ctx["SECTIONS"]
    PG["pg_ux_prod"] = _production(T, f_ele)
    PG["pg_ux_rap"] = _reports(ctx, T, f_ele)
    PG["pg_ux_dok"] = page("pg_ux_dok", [
        data_widget(0, 0, 24, 14, t_zle, "table", {}, name="Work orders",
                    visible_fields=[fk(f_zle, x) for x in ("Work order", "Product", "Customer", "Due date", "Status")],
                    record_layout_id=RL_DEFAULT_ID),
        data_widget(0, 14, 24, 18, t_dok, "table", {"rowHeight": "L"}, name="Documentation",
                    visible_fields=[fk(f_dok, x) for x in ("Document", "Kind", "Version", "Date", "Files")],
                    record_layout_id=RL_DEFAULT_ID)])
    # tree and matrix as VIEWS of a data widget; the page has them as widgets already
    f_spr, t_spr = ctx["F"]["spr"], ctx["T"]["spr"]
    PG["pg_ux_struk"]["views"][0]["sections"][0]["body"]["layout"] += [
        data_widget(0, 48, 10, 30, t_spr, "tree", {
            "parentFieldId": fk(f_spr, "Part of set"), "slot1FieldId": fk(f_spr, "Name"),
            "startOpen": "all", "showCounts": True}, name="Tree", record_layout_id=RL_DEFAULT_ID),
        data_widget(10, 48, 14, 30, t_spr, "matrix", {
            "rowFieldId": fk(f_spr, "Category"), "colFieldId": fk(f_spr, "Yard"),
            "labelFieldId": fk(f_spr, "Name"), "showEmpty": True}, name="Matrix",
            record_layout_id=RL_DEFAULT_ID)]
    PAGES.update({
        "reports":   ("pg_ux_rap",  "Reports",       "ChartColumn"),
        "production": ("pg_ux_prod", "Production",     "Network"),
        "documents":  ("pg_ux_dok",  "Documentation",  "FolderOpen"),
    })
    i = next(n for n, s in enumerate(SECTIONS) if s[0] == "finance")
    fin = SECTIONS[i]
    SECTIONS[i] = (fin[0], fin[1], fin[2], list(fin[3]) + ["reports"])
    SECTIONS.insert(i, ("workshop", "Workshop", "Factory", ["production", "documents"]))
    return T
