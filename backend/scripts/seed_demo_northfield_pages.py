# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/seed_demo_northfield_pages.py -- T2396 S3: the pages of the rental demo.

Start (Dashboard, Today in the yard, My day, My route), Rental (Bookings, Booking board,
Fleet planner, Take a booking, Enquiries) and Fleet (Fleet, Fleet structure, Hand-overs,
Labels) of _t2396/APP_MAP.md section 4, the record cards Booking, Equipment, Handover,
Customer (+ Enquiry for its two buttons) of section 4b and their forms.

Everything is configuration written by code, so the nightly reset and a rebuild give the
same screens back. seed_demo_northfield.main() calls build_and_write(); on its own this
file rewrites only the configuration of an already seeded tenant (seconds, not the
12 minutes of the data seed):

  cd /path/to/edablo && set -a && . ./.env && set +a \\
    && PANEL_DATA_DIR=/path/to/edablo-data python3 backend/scripts/seed_demo_northfield_pages.py

Rules every widget here follows (the brief):
  * a table has search, sort, filter and group on, import and export off; a new record
    comes only from a button that opens a form (allowAddRow false);
  * date filters use relative tokens ("today", "this_month"), never a fixed date, because
    the computed fields (Overdue, Hours to next service) count with the server's today();
  * every stat tile opens the table with its filter set (onClick filtered_list);
  * every record card: first section open, the rest folded, each with a colour and a
    lucide icon, "Change history" last.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.realpath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

from demo_seed_kit import (                               # noqa: E402
    RL_DEFAULT_ID, RL_ROW_H, RULES_GREEN, RULES_NEUTRAL, RULES_ZERO_GOOD, cond, data_widget,
    fill_stat_lists, filters, record_form, record_layout, rl_field, sidebar_files, stat_widget,
    table_fields, vid, wid, write_configs, write_record_forms, write_record_layouts,
)
import demo_rental_story as story                         # noqa: E402
import seed_demo_ux as H                                  # noqa: E402

from backend import recordlayout_schema as rls            # noqa: E402
from backend.baserow_admin import _br_j                   # noqa: E402
from backend.tenant_settings import save_tenant_roles     # noqa: E402

OFFICE, YARD, MECH, DRIVER, VISITOR = "role1", "role2", "role3", "role4", "role5"
ROLE_LABELS = ("Office", "Yard", "Mechanic", "Driver", "Visitor")
TODAY = "today"            # relative on purpose, see the module docstring
DEPOT = story.DEPOT
FORM_BOOKING = "fm_new_booking"
FORM_HANDOVER = "fm_handover"
FORM_WIZARD = "fm_wizard"
FORM_CONVERT = "fm_convert"

# The table standard of the brief, written out because the runtime defaults are the
# opposite for most of them (widgets/Table/index.jsx: search/sort/filter/group off,
# export ON when the key is absent).
TABLE_STD = {"allowUserSearch": True, "allowUserSort": True, "userFilterButton": True,
             "allowUserGrouping": True, "allowExcelImport": False, "allowExport": False,
             "allowAddRow": False, "allowEnlarge": True}
LINK_OFF = {"allowLink": False, "allowUnlink": False}
# The chips of the categories are pastels and two of them read alike as dots.
CATEGORY_COLORS = {"Earthmoving": "#ef4444", "Access": "#f97316", "Compaction": "#10b981",
                   "Concrete & tools": "#a855f7", "Power & climate": "#14b8a6", "Attachments": "#3b82f6"}


# ------------------------------------------------------------- field maps ---

class Fields:
    """name -> 'field_<id>' for every table, read once from the live schema. A name
    that is not there raises here, at build time, not as a dead column on a page."""

    def __init__(self, T):
        self.T = T
        self.ids = {name: {f["name"]: f["id"] for f in table_fields(tid)} for name, tid in T.items()}
        self.raw = {name: {f["name"]: f for f in table_fields(tid)} for name, tid in T.items()}

    def __call__(self, table, name):
        try:
            return "field_%d" % self.ids[table][name]
        except KeyError:
            raise SystemExit(f"ABORT: field {table}.{name} does not exist") from None

    def fmap(self, table):
        return self.ids[table]

    def option_id(self, table, field, value):
        for o in self.raw[table][field].get("select_options") or []:
            if o["value"] == value:
                return str(o["id"])
        raise SystemExit(f"ABORT: {table}.{field} has no option {value!r}")


def cells(*fids):
    return [{"fieldId": f} for f in fids]


# ------------------------------------------------------------ page pieces ---

def psec(title, desc, icon, widgets, collapsed=False):
    """A page section with a visible header (title, description, lucide icon)."""
    return {"id": "sec_" + wid()[2:10],
            "header": {"visible": True, "title": title, "description": desc, "titleIcon": icon,
                       "headingSize": "sm", "frameStyle": "none", "bgColor": "none", "buttons": [],
                       "defaultCollapsed": bool(collapsed), "print": True,
                       "pdf": {"enabled": False, "header": False, "orientation": "auto", "colors": True,
                               "title": "", "filename": "", "visibleTo": [], "ownerOnly": False}},
            "body": {"kind": "composer", "layout": widgets}}


def under(head, widgets):
    """The widgets moved down by the height of `head`, with `head` on top."""
    top = max(w["h"] for w in head)
    return head + [dict(w, y=w["y"] + top) for w in widgets]


def mkpage(page_id, sections):
    return {"pageId": page_id, "_v": 3, "_gridRes": 2,
            "views": [{"id": vid(), "label": "View 1", "sections": sections}]}


def table(x, y, w, h, tid, cols, name, sort=None, group=None, tabs=None, dev=None,
          form=None, extra=None, codes=None, title=None, widths=None):
    tc = dict(TABLE_STD)
    if tabs:
        tc.update(tabs)
    if extra:
        tc.update(extra)
    if form is not None:
        if not form:                       # T927: an empty form id opens nothing but "No form selected"
            raise SystemExit(f"ABORT: table widget {name!r} offers a new record without a form id")
        tc.update({"allowCreateRecord": True, "addFormId": form})
    else:
        tc["allowCreateRecord"] = False
    tc["colOrder"] = list(cols)
    if title:
        tc.update({"title": title, "titleMode": "visible", "headingSize": "sm"})
    if widths:
        tc["colWidths"] = dict(widths)
    codes = codes or {}                    # {field: "qr" | "code128" | "ean13"}
    tc["columns"] = {c: ({"visible": True, "codeAs": codes[c]} if c in codes else {"visible": True}) for c in cols}
    return data_widget(x, y, w, h, tid, "table", tc, visible_fields=list(cols), sort=sort,
                       group=group, name=name, dev_filter=dev, record_layout_id=RL_DEFAULT_ID)


def label_pdf(field_id, label, kind):
    """The printer of a table opens on a label sheet of this column."""
    return {"enabled": True, "labels": {"enabled": True, "codeFieldId": field_id, "codeFieldLabel": label,
                                        "kind": kind, "cols": 3, "wMm": 70, "hMm": 37, "showText": True}}


def card_lines(tc):
    """The gallery card reads `lines` (Kanban/List read slot1/slot2): derive one from the other."""
    if tc.get("slot1FieldId") and not tc.get("lines"):
        tc["lines"] = [{"size": "main", "visibility": "always", "fields": [{"fieldId": tc["slot1FieldId"]}]}] + [
            {"size": "sub", "visibility": "always", "fields": [c]} for c in tc.get("slot2Fields") or []]
    return tc


def view(vtype, name, tc, sort=None, group=None):
    if vtype == "gallery":
        card_lines(tc)
    return {"viewId": vid(), "name": name, "type": vtype, "userFilter": {}, "visibleFields": [],
            "sort": sort or [], "group": group or [], "typeConfig": tc}


def tabs_cfg(tabs, all_label="All", all_icon="List", default="all"):
    return {"allTab": {"id": "all", "label": all_label, "icon": all_icon}, "defaultTabId": default,
            "userTabs": [{"id": t, "label": lbl, "icon": icon, "filters": filters(*cs)}
                         for t, lbl, icon, cs in tabs],
            "showTabCounts": True, "filterPersistence": "reset"}


def stat(x, y, tid, title, desc, conds, rules, w=6, h=8, lst=None, **more):
    s = stat_widget(x, y, tid, title, desc, conds, rules, w=w, h=h, list_fields=lst)
    s["config"].update(more)
    return s


def chart(x, y, w, h, tid, kind, title, xf, xlabel, yagg="count", yfield="", ylabel="",
          group=None, bucket=None, **more):
    cfg = {"tableId": str(tid), "chartType": kind, "orientation": "vertical", "stacking": "none",
           "legend": "bottom", "title": title, "titleMode": "visible", "headingSize": "sm",
           "align": "left", "print": True,
           "x": {"fieldId": xf, "fieldLabel": xlabel, "sort": "x", "order": "asc",
                 "includeEmpty": False, "filter": None},
           "y": {"agg": yagg, "fieldId": yfield, "fieldLabel": ylabel, "label": ylabel},
           "y2": None, "group": group, "filters": filters()}
    if bucket:
        cfg["x"]["dateBucket"] = bucket
    cfg.update(more)
    return {"id": wid(), "type": "chart", "x": x, "y": y, "w": w, "h": h, "config": cfg}


def text(x, y, w, h, title, body):
    return {"id": wid(), "type": "text", "x": x, "y": y, "w": w, "h": h,
            "config": {"title": title, "titleMode": "visible" if title else "hidden",
                       "headingSize": "sm", "description": body}}


# ------------------------------------------------------- record-card pieces ---

def hdr(sec, title, icon, color, collapsed):
    sec["header"].update({"visible": True, "title": title, "titleIcon": icon, "bgColor": color,
                          "frameStyle": "border", "defaultCollapsed": bool(collapsed)})
    return sec


def csec(sid, title, icon, color, collapsed, grid, widgets, buttons=None, pdf=None):
    sec = {"id": sid, "header": {"buttons": buttons or [], "print": True},
           "body": {"kind": "composer", "grid": grid, "widgets": widgets}}
    if pdf:
        sec["header"]["pdf"] = pdf
    return hdr(sec, title, icon, color, collapsed)


def fsec(tid, idx, title, icon, color, collapsed, items, fmap, below=()):
    """A section of field widgets (rl_section flow) plus whole-width widgets under them."""
    from demo_seed_kit import rl_section
    sec = rl_section(tid, idx, title, items, fmap)
    grid = sec["body"]["grid"]
    y = max((g["y"] + g["h"] for g in grid), default=0)
    for key, h, widget in below:
        grid.append({"i": key, "x": 0, "y": y, "w": 24, "h": h})
        sec["body"]["widgets"][key] = widget
        y += h
    return hdr(sec, title, icon, color, collapsed)


def history_sec(sid, comments=True):
    grid = [{"i": "w_hist", "x": 0, "y": 0, "w": 12 if comments else 24, "h": 18}]
    widgets = {"w_hist": {"type": "history", "config": {"title": "Change history", "titleMode": "hidden"}}}
    if comments:
        grid.append({"i": "w_comm", "x": 12, "y": 0, "w": 12, "h": 18})
        widgets["w_comm"] = {"type": "comments", "config": {}}
    return csec(sid, "Change history", "History", "slate", True, grid, widgets)


def btn(bid, label, icon, color, action, confirm=None):
    return {"id": bid, "buttonId": bid, "label": label, "icon": icon, "color": color, "roles": [],
            "ownerOnly": False, "hidden": False, "visibility": "visible", "action": action,
            "confirm": {"required": bool(confirm), "message": confirm or ""}}


def set_values(values):
    return {"kind": "setValues", "values": values}


def open_form(tid, form_id):
    return {"kind": "form", "tableId": str(tid), "formId": form_id, "url": ""}


def linked(field_id, child_tid, vtype, tc, title, view_id, newest=None, dev=None):
    """`newest`: the date field a history list starts from, latest first."""
    tc = dict(tc)
    tc.update(LINK_OFF)
    tc.setdefault("recordLayoutId", RL_DEFAULT_ID)
    return {"type": "linked", "config": {
        "fieldId": field_id, "title": title, "size": "default", "titleMode": "hidden",
        "descriptionMode": "off", "defaultViewType": vtype, "displayMode": view_id,
        "allowLink": False, "allowUnlink": False,
        "envelope": {"_v": 2, "type": "data",
                     "shared": {"databaseId": "baserow", "tableId": int(child_tid),
                                "developerFilter": dev or filters(), "permissions": {}},
                     "views": [{"viewId": view_id, "name": title, "type": vtype, "userFilter": {},
                                "visibleFields": [], "sort": [{"id": newest, "desc": True}] if newest else [],
                                "group": [], "typeConfig": tc}],
                     "viewAccess": {"enabledTypes": [vtype], "defaultViewId": view_id,
                                    "allowUserSwitch": False}}}}


def table_tc(cols):
    return {"colOrder": list(cols), "columns": {c: {"visible": True} for c in cols}}


# ------------------------------------------------------------ record cards ---

def layouts(T, F):
    f = F
    B, E, HO, C, EQ = "Bookings", "Equipment", "Handovers", "Customers", "Enquiries"
    st = f(B, "Status")
    out = {}

    # Booking
    bk = record_layout(T[B], F.fmap(B), [("Booking", [("Number", 6)])])
    flow = csec("sec_bk_flow", "Flow", "Workflow", "amber", False, [
        {"i": "w_stages", "x": 0, "y": 0, "w": 24, "h": 6},
        {"i": "w_buttons", "x": 0, "y": 6, "w": 24, "h": 4}], {
        "w_stages": {"type": "stages", "config": {"fieldId": st}},
        "w_buttons": {"type": "buttons", "config": {"buttons": [
            btn("b_handover", "Hand over", "ArrowRightLeft", "orange", open_form(T[HO], FORM_HANDOVER)),
            btn("b_takeback", "Take back", "Undo2", "green", set_values({st: "Returned"}),
                "Confirm that the machine is back in the yard?"),
            btn("b_invoice", "Create invoice", "Receipt", "purple", set_values({st: "Invoiced"}),
                "Mark this booking as invoiced?"),
            btn("b_cancel", "Cancel", "XCircle", "red", set_values({st: "Cancelled"}),
                "Cancel this booking?")]}}})
    summary = csec("sec_bk_sum", "Summary", "FileText", "blue", True, [
        {"i": "w_txt", "x": 0, "y": 0, "w": 16, "h": 6},
        {"i": "w_inv", "x": 16, "y": 0, "w": 8, "h": 6}], {
        "w_txt": {"type": "text", "config": {"title": "", "titleMode": "hidden", "description":
                  "Booking **{{%s}}** for {{%s}}: {{%s}} from {{%s}} to {{%s}} ({{%s}} days), {{%s}}."
                  % (f(B, "Number"), f(B, "Customer"), f(B, "Equipment"), f(B, "From"), f(B, "To"),
                     f(B, "Days"), f(B, "Transport"))}},
        "w_inv": {"type": "stat", "config": {"fieldId": f(B, "Invoices"), "stat": {
            "title": "Invoiced (gross)", "aggregation": "sum", "field": f("Invoices", "Gross"),
            "textSize": "lg", "align": "center", "titleMode": "visible", "onClick": {"action": "list"}}}}})
    fm = F.fmap(B)
    booking = fsec(T[B], 2, "Booking", "CalendarDays", "blue", True, [
        ("Number", 8), ("Status", 8), ("Booked on", 8), ("Customer", 12), ("Ordered by", 12),
        ("Equipment", 12), ("Adviser", 12), ("From", 8), ("To", 8), ("Days", 8),
        ("Machine photo", 24, 12)], fm)
    billing = fsec(T[B], 3, "Billing", "Euro", "green", True, [
        ("Daily rate", 8), ("Discount %", 8), ("Value", 8), ("Transport", 8), ("Transport fee", 8),
        ("Invoiced net", 8), ("Open amount", 8)], fm)
    dl_cols = [f("Deliveries", x) for x in ("Delivery no.", "Kind", "Date", "Time window", "Driver", "Status")]
    delivery = fsec(T[B], 4, "Delivery", "Truck", "purple", True, [("Site address", 24, 12)], fm, below=[
        ("w_dl", 12, linked(f(B, "Deliveries"), T["Deliveries"], "table", table_tc(dl_cols),
                            "Deliveries", "v_bk_dl"))])
    docs = csec("sec_bk_docs", "Documents", "Paperclip", "slate", True, [
        {"i": "w_tabs", "x": 0, "y": 0, "w": 24, "h": 14}], {
        "w_tabs": {"type": "tabs", "config": {"tabs": [
            {"tabId": "t_ho", "fieldId": f(B, "Handovers"), "label": "Handovers", "display": "table",
             "visibleFields": [f("Handovers", x) for x in ("Document", "Handed over on", "Returned on", "Condition on return")]},
            {"tabId": "t_inv", "fieldId": f(B, "Invoices"), "label": "Invoices", "display": "table",
             "visibleFields": [f("Invoices", x) for x in ("Number", "Kind", "Issued on", "Gross", "Status")]}]}}})
    bk["layouts"][0]["sections"] = [flow, summary, booking, billing, delivery, docs, history_sec("sec_bk_hist")]
    out[T[B]] = bk

    # Equipment
    fm = F.fmap(E)
    eq = record_layout(T[E], fm, [("Machine", [("Name", 6)])])
    sv_cols = [f("Service orders", x) for x in ("Order", "Kind", "Planned date", "Done on", "Status")]
    busy = {"startFieldId": f(B, "From"), "endFieldId": f(B, "To"), "labelFieldId": f(B, "Customer"),
            "zoom": "month", "rowHeight": "S", "allowDragEdit": False,
            "colorRules": {"backgroundField": st, "backgroundFieldLabel": "Status", "background": [], "leftBorder": []}}
    soon = filters(cond(f(B, "To")[6:], "Date", "date_is_on_or_after", "days_ago::30", "To"))
    past = filters(cond(f(B, "From")[6:], "Date", "date_is_on_or_before", TODAY, "From"))
    earn = {"chartType": "bar", "orientation": "vertical", "stacking": "none", "legend": "none",
            "title": "Revenue per month", "titleMode": "visible", "headingSize": "sm",
            "x": {"fieldId": f(B, "From"), "fieldLabel": "From", "dateBucket": "month", "sort": "x",
                  "order": "asc", "includeEmpty": False, "filter": None},
            "y": {"agg": "sum", "fieldId": f(B, "Billable value"), "fieldLabel": "Billable value",
                  "label": "Revenue"}, "y2": None, "group": None}
    eq["layouts"][0]["sections"] = [
        fsec(T[E], 0, "Machine", "Truck", "amber", False, [
            ("Photo", 12, 16), ("Name", 12), ("Inventory number", 6), ("State", 6), ("Category", 6),
            ("Yard", 6), ("Maker / Model", 12), ("Year built", 6), ("Code", 6)], fm),
        fsec(T[E], 1, "Rates", "Euro", "green", True, [("Daily rate", 8), ("Deposit", 8),
                                                       ("Replacement value", 8)], fm),
        fsec(T[E], 2, "Meter and service", "Gauge", "orange", True, [
            ("Hour meter", 6), ("Service interval [h]", 6), ("Hours to next service", 6),
            ("Hours at last service", 6), ("Needs statutory inspection", 12), ("Inspection valid until", 12)],
            fm, below=[("w_so", 12, linked(f(E, "Service orders"), T["Service orders"], "table",
                                          table_tc(sv_cols), "Service orders", "v_eq_so",
                                          newest=f("Service orders", "Planned date")))]),
        csec("sec_eq_busy", "Bookings", "CalendarRange", "blue", True,
             [{"i": "w_busy", "x": 0, "y": 0, "w": 24, "h": 22}],
             {"w_busy": linked(f(E, "Bookings"), T[B], "timeline", busy, "Bookings", "v_eq_busy", dev=soon)}),
        fsec(T[E], 4, "Earnings", "TrendingUp", "green", True, [
            ("Utilisation 12 m", 8), ("Rented days 12 m", 8), ("Revenue 12 m", 8),
            ("Booked until", 12), ("Next booking from", 12)], fm,
            below=[("w_earn", 14, linked(f(E, "Bookings"), T[B], "chart", dict(earn, filters=past), "Revenue per month", "v_eq_earn"))]),
        fsec(T[E], 5, "Set", "Network", "slate", True, [("Part of set", 24)], fm),
        history_sec("sec_eq_hist", comments=False)]
    out[T[E]] = eq

    # Handover
    fm = F.fmap(HO)
    ho = record_layout(T[HO], fm, [("Hand-over", [("Document", 6)])])
    ho["layouts"][0]["sections"] = [
        fsec(T[HO], 0, "Hand-over", "ArrowRightLeft", "amber", False, [
            ("Document", 8), ("Booking", 8), ("Handed over by", 8), ("Equipment", 12), ("Customer", 12),
            ("Machine photo", 24, 12), ("Handed over on", 8), ("Hours out", 8), ("Fuel out", 8), ("Photos out", 24, 10)], fm),
        fsec(T[HO], 1, "Return", "Undo2", "green", True, [
            ("Return due", 8), ("Returned on", 8), ("Taken back by", 8), ("Hours in", 8), ("Fuel in", 8),
            ("Hours used", 8), ("Condition on return", 12), ("Overdue", 12), ("Damage notes", 24, 8),
            ("Photos in", 24, 10)], fm),
        csec("sec_ho_sig", "Signature", "PenLine", "blue", True,
             [{"i": "w_sig", "x": 0, "y": 0, "w": 12, "h": 10}],
             {"w_sig": {"type": "signature", "config": {"fieldId": f(HO, "Customer signature"),
                                                        "mode": "replace", "penWidth": 2.2, "editable": True}}}),
        history_sec("sec_ho_hist")]
    out[T[HO]] = ho

    # Customer
    fm = F.fmap(C)
    cu = record_layout(T[C], fm, [("Company", [("Name", 6)])])
    ct_cols = [f("Contacts", x) for x in ("Full name", "Role", "Phone", "Email", "Main contact")]
    md = {"recordLayoutId": RL_DEFAULT_ID, "slot1FieldId": f(B, "Number"),
          "slot2Fields": cells(f(B, "Equipment"), f(B, "From"), f(B, "Status"))}
    piv = {"rows": {"fieldId": f(B, "From"), "dateBucket": "month", "order": "asc"},
           "metrics": [{"_id": "m1", "label": "Bookings", "agg": "count"},
                       {"_id": "m2", "label": "Invoiced net", "agg": "sum", "fieldId": f(B, "Invoiced net")}]}
    turn = dict(earn, title="Invoiced per month", filters=filters(cond(f(B, "From")[6:], "Date", "date_is_on_or_before", TODAY, "From")),
                y={"agg": "sum", "fieldId": f(B, "Invoiced net"),
                                                     "fieldLabel": "Invoiced net", "label": "Invoiced net"})
    cu["layouts"][0]["sections"] = [
        fsec(T[C], 0, "Company", "Building2", "amber", False, [
            ("Logo", 6, 8), ("Name", 18), ("Type", 6), ("Status", 6), ("Account manager", 6),
            ("VAT number", 8), ("Phone", 8), ("Email", 8), ("City", 8), ("Address", 24, 12)], fm),
        fsec(T[C], 1, "Money", "Euro", "green", True, [
            ("Credit limit", 6), ("Open balance", 6), ("Credit used", 6), ("Payment habit", 6),
            ("Turnover 12 m", 8), ("Bookings count", 8), ("Last booking", 8)], fm),
        csec("sec_cu_ct", "Contacts", "Users", "blue", True, [{"i": "w_ct", "x": 0, "y": 0, "w": 24, "h": 12}],
             {"w_ct": linked(f(C, "Contacts"), T["Contacts"], "table", table_tc(ct_cols), "Contacts", "v_cu_ct")}),
        csec("sec_cu_bk", "Bookings", "CalendarClock", "purple", True,
             [{"i": "w_bk", "x": 0, "y": 0, "w": 24, "h": 18}],
             {"w_bk": linked(f(C, "Bookings"), T[B], "master_detail", md, "Bookings", "v_cu_bk")}),
        csec("sec_cu_turn", "Turnover", "BarChart3", "green", True, [
            {"i": "w_piv", "x": 0, "y": 0, "w": 12, "h": 14}, {"i": "w_tch", "x": 12, "y": 0, "w": 12, "h": 14}],
            {"w_piv": linked(f(C, "Bookings"), T[B], "pivot", piv, "Per month", "v_cu_piv"),
             "w_tch": linked(f(C, "Bookings"), T[B], "chart", turn, "Invoiced per month", "v_cu_tch")}),
        history_sec("sec_cu_hist")]
    out[T[C]] = cu

    # Enquiry: only what P9's buttons need (the full card is slice S4)
    fm = F.fmap(EQ)
    en = record_layout(T[EQ], fm, [("Request", [("Enquiry", 6)])])
    est = f(EQ, "Status")
    en["layouts"][0]["sections"] = [
        fsec(T[EQ], 0, "Request", "Inbox", "blue", False, [
            ("Enquiry", 8), ("Received on", 8), ("Source", 8), ("Company", 12), ("Contact name", 12),
            ("Email", 12), ("Phone", 12), ("Category wanted", 8), ("From", 8), ("To", 8),
            ("Machine wanted", 24), ("Message", 24, 8)], fm),
        csec("sec_en_conv", "Conversion", "ArrowRight", "green", True, [
            {"i": "w_st", "x": 0, "y": 0, "w": 24, "h": 6}, {"i": "w_btn", "x": 0, "y": 6, "w": 24, "h": 4}], {
            "w_st": {"type": "stages", "config": {"fieldId": est}},
            "w_btn": {"type": "buttons", "config": {"buttons": [
                btn("b_convert", "Convert to booking", "ArrowRight", "green", open_form(T[B], FORM_CONVERT)),
                btn("b_lost", "Mark lost", "XCircle", "red", set_values({est: "Lost"}),
                    "Mark this enquiry as lost?")]}}}),
        history_sec("sec_en_hist")]
    out[T[EQ]] = en

    for tid, env in list(out.items()):
        fresh = rls.normalize_record_layouts({"layouts": env["layouts"]}, tid)
        fresh["_gridRes"] = rls.GRID_RES
        fresh[rls.CLICK_LAYOUT_KEY] = RL_DEFAULT_ID
        out[tid] = env = fresh
        errs = rls.validate_record_layouts(env)
        if errs:
            raise SystemExit("ABORT: record layout invalid: " + "; ".join(errs))
    return out


# The strip that stays on top of a card while it scrolls: which record, for whom, in what state.
CARD_HEADERS = {
    "Bookings": ("Number", "Customer", "Equipment", "Status"), "Equipment": ("Inventory number", "Name", "State"),
    "Handovers": ("Document", "Customer", "Equipment"), "Customers": ("Name", "City", "Status"),
    "Enquiries": ("Enquiry", "Company", "Status"), "Invoices": ("Number", "Customer", "Status"),
    "Service orders": ("Order", "Equipment", "Status"), "Deliveries": ("Delivery no.", "Customer", "Status"),
    "Employees": ("Full name", "Job", "Yard"), "Parts": ("Part no.", "Name", "Stock state")}


def card_headers(LAY, T, F):
    for table, names in CARD_HEADERS.items():
        w = 24 // len(names)
        for layout in LAY[T[table]]["layouts"]:
            layout["headerGrid"] = [{"i": "h_%d" % i, "x": i * w, "y": 0, "w": w, "h": RL_ROW_H}
                                    for i in range(len(names))]
            layout["headerWidgets"] = {"h_%d" % i: rl_field(F(table, n), n, editable=False)
                                       for i, n in enumerate(names)}
        errs = rls.validate_record_layouts(LAY[T[table]])
        if errs:
            raise SystemExit(f"ABORT: header of {table}: " + "; ".join(errs))


def forms(T, F):
    import seed_demo_northfield_s5 as S5
    B, HO, C = "Bookings", "Handovers", "Customers"
    req = ("Customer", "Equipment", "From", "To")
    fb = record_form(T[B], F.fmap(B), [
        ("Customer", [("Customer", 12), ("Ordered by", 12)]),
        ("Machine and dates", [("Equipment", 24), ("From", 8), ("To", 8), ("Daily rate", 8)]),
        ("Transport and site", [("Transport", 12), ("Transport fee", 12), ("Site address", 24, 10)]),
        ("Notes", [("Status", 8), ("Adviser", 8), ("Booked on", 8), ("Notes", 24, 6)]),
    ], "New booking", required=req)
    fb["forms"][0]["formId"] = FORM_BOOKING
    wiz = record_form(T[B], F.fmap(B), [
        ("Customer and contact", [("Customer", 12), ("Ordered by", 12), ("Adviser", 12), ("Booked on", 12)]),
        ("Machine and dates", [("Equipment", 24), ("From", 8), ("To", 8), ("Daily rate", 8), ("Discount %", 8)]),
        ("Transport and site", [("Transport", 12), ("Transport fee", 12), ("Site address", 24, 10)]),
        ("Summary", [("Status", 12), ("Notes", 24, 8)]),
    ], "Take a booking", required=req)["forms"][0]
    wiz.update({"formId": FORM_WIZARD, "submitLabel": "Create booking", "default": False})
    conv = record_form(T[B], F.fmap(B), [
        ("Booking", [("Customer", 12), ("Equipment", 12), ("From", 8), ("To", 8), ("Daily rate", 8),
                     ("Transport", 12), ("Site address", 12), ("Enquiry", 24)]),
    ], "Convert to booking", required=req)["forms"][0]
    conv.update({"formId": FORM_CONVERT, "submitLabel": "Create booking", "default": False})
    fb["forms"] += [wiz, conv]
    hof = record_form(T[HO], F.fmap(HO), [
        ("Hand-over", [("Booking", 12), ("Handed over on", 12), ("Handed over by", 24),   # Document: A1 numbers it
                       ("Hours out", 12), ("Fuel out", 12), ("Photos out", 24, 10)]),
    ], "Hand over", required=("Booking", "Handed over on"))
    hof["forms"][0]["formId"] = FORM_HANDOVER
    S5.form_defaults(hof["forms"][0], F, HO, {"Handed over on": "now"})
    cuf = record_form(T[C], F.fmap(C), [
        ("Company", [("Name", 12), ("Type", 12), ("VAT number", 12), ("City", 12), ("Phone", 12),
                     ("Email", 12), ("Account manager", 12), ("Credit limit", 12), ("Address", 24, 10)]),
    ], "New customer", required=("Name", "Type"))
    out = {T[B]: fb, T[HO]: hof, T[C]: cuf}
    for env in out.values():
        errs = rls.validate_record_forms(env)
        if errs:
            raise SystemExit("ABORT: record form invalid: " + "; ".join(errs))
    return out


# ------------------------------------------------------------------- pages ---

def row_id(tid, primary, value):
    for r in H.all_rows(tid):
        if r.get(primary) == value:
            return r["id"]
    raise SystemExit(f"ABORT: no row {value!r} in table {tid}")


def pages(T, F, logo_name, plan_name):
    f = F
    B, E, HO, EN, C = "Bookings", "Equipment", "Handovers", "Enquiries", "Customers"
    bst, est = f(B, "Status"), f(E, "State")

    def c(table, field, uidt, op, value=""):
        return cond(f(table, field)[6:], uidt, op, value, field)

    PG = {}
    inv_cols = [f("Invoices", x) for x in ("Number", "Customer", "Kind", "Issued on", "Payment due", "Net",
                                           "Gross", "Open amount", "Status")]
    # ---------------------------------------------------------------- P1 Dashboard
    import seed_demo_northfield_s4 as S4
    import seed_demo_northfield_s5 as S5
    rev = stat(0, 8, T["Invoices"], "Revenue this month", "Net of invoices issued this month",
               [c("Invoices", "Issued on", "Date", "date_is", "this_month")], RULES_NEUTRAL, w=5, h=10,
               aggregation="sum", field=f("Invoices", "Net"), lst=inv_cols, decimals=0)
    ho_cols = [f(HO, x) for x in ("Document", "Equipment", "Customer", "Handed over on", "Returned on",
                                  "Handed over by", "Taken back by")]
    PG["nf_dashboard"] = mkpage("nf_dashboard", [
        psec("Today", "Live counts; a tile opens its list", "Gauge", under([
            {"id": wid(), "type": "image", "x": 0, "y": 0, "w": 6, "h": 8, "config": {
                "srcMode": "upload", "fileName": logo_name, "mimeType": "image/png", "fit": "contain",
                "align": "left", "alt": "Northfield Rentals", "titleMode": "hidden"}},
            text(6, 0, 18, 8, "", "**Construction equipment for hire in Berlin.** What is out today, what comes "
                                  "back and what needs attention."),
        ], [
            stat(0, 0, T[E], "Out on hire", "Machines with State: Rented",
                 [c(E, "State", "SingleSelect", "equal", "Rented")], RULES_NEUTRAL),
            stat(6, 0, T[B], "Returns due today", "Bookings out that end today",
                 [c(B, "To", "Date", "date_is", TODAY), c(B, "Status", "SingleSelect", "equal", "Out")],
                 RULES_NEUTRAL),
            stat(12, 0, T[B], "Overdue returns", "Out, and the end date has passed",
                 [c(B, "To", "Date", "date_is_before", TODAY), c(B, "Status", "SingleSelect", "equal", "Out")],
                 RULES_ZERO_GOOD),
            stat(18, 0, T[E], "Service due < 25 h", "Hours to next service below 25",
                 [c(E, "Service interval [h]", "Number", "not_empty"),
                  c(E, "Hours to next service", "FormulaNumber", "lower_than", "25")], RULES_ZERO_GOOD),
            rev,
            S4.vs_last_month(5, 8, T, f, w=5, h=10),
            stat(10, 8, T["Invoices"], "Open receivables", "Gross not paid yet", [], RULES_NEUTRAL, w=5, h=10,
                 aggregation="sum", field=f("Invoices", "Open amount"), decimals=0, lst=inv_cols),
            stat(15, 8, T["Monthly figures"], "Fleet utilisation this month", "Rented / available machine-days, %",
                 [c("Monthly figures", "Month start", "Date", "date_is", "this_month")], RULES_GREEN, w=5, h=10,
                 aggregation="max", field=f("Monthly figures", "Utilisation %"), decimals=0, suffix="%",
                 lst=[f("Monthly figures", x) for x in ("Month", "Available machine-days",
                                                        "Rented machine-days", "Utilisation %", "Revenue")]),
            stat(20, 8, T[EN], "New enquiries", "Waiting for a quote",
                 [c(EN, "Status", "SingleSelect", "equal", "New")], RULES_ZERO_GOOD, w=4, h=10),
            chart(0, 18, 16, 20, T["Monthly figures"], "line", "Revenue per month, 12 months",
                  f("Monthly figures", "Month start"), "Month", "sum", f("Monthly figures", "Revenue"),
                  "Revenue", bucket="month"),
            chart(16, 18, 8, 20, T[E], "donut", "Fleet by state", est, "State"),
            {"id": wid(), "type": "alerts", "x": 0, "y": 38, "w": 12, "h": 26, "config": {
                "title": "Needs attention", "titleMode": "visible", "showQuiet": True, "refreshSec": 60,
                "rules": [
                    {"key": "r_ret", "label": "Overdue returns", "tableId": str(T[B]),
                     "aggregation": "count_records", "op": "gt", "threshold": 0, "severity": "red",
                     "filters": filters(c(B, "To", "Date", "date_is_before", TODAY),
                                        c(B, "Status", "SingleSelect", "equal", "Out")),
                     "quietLabel": "Every machine came back on time"},
                    {"key": "r_insp", "label": "Statutory inspections expired", "tableId": str(T[E]),
                     "aggregation": "count_records", "op": "gt", "threshold": 0, "severity": "red",
                     "filters": filters(c(E, "Inspection valid until", "FormulaDate", "date_is_before", TODAY)),
                     "quietLabel": "All inspections are valid"},
                    {"key": "r_inv", "label": "Invoices overdue more than 30 days", "tableId": str(T["Invoices"]),
                     "aggregation": "count_records", "op": "gt", "threshold": 0, "severity": "amber",
                     "filters": filters(c("Invoices", "Status", "SingleSelect", "equal", "Overdue"),
                                        c("Invoices", "Payment due", "Date", "date_is_before", "days_ago::30"))},
                    {"key": "r_credit", "label": "Customers over the credit limit", "tableId": str(T[C]),
                     "aggregation": "count_records", "op": "gt", "threshold": 0, "severity": "amber",
                     "filters": filters(c(C, "Credit used", "FormulaNumber", "higher_than", "100"))},
                    {"key": "r_parts", "label": "Parts below reorder level", "tableId": str(T["Parts"]),
                     "aggregation": "count_records", "op": "gt", "threshold": 0, "severity": "info",
                     "filters": filters(c("Parts", "Stock state", "Formula", "equal", "Low"))}]}},
            # Latest bookings instead of the activity feed: seeded rows carry no audit events, so the
            # feed was empty on a fresh demo (reported FOR MAINTAINER in T2396 S3)
            table(12, 38, 12, 26, T[B], [f(B, "Number"), f(B, "Customer"), f(B, "Equipment"),
                                         f(B, "Booked on"), f(B, "Status")], "Latest bookings",
                  sort=[{"id": f(B, "Booked on"), "desc": True}], title="Latest bookings"),
            table(0, 64, 24, 18, T[HO], ho_cols, "Today's hand-overs and returns",
                  title="Today's hand-overs and returns", sort=[{"id": f(HO, "Handed over on"), "desc": False}],
                  dev={"logicalOperator": "or", "conditions": [
                      c(HO, "Handed over on", "Date", "date_is", TODAY),
                      c(HO, "Returned on", "Date", "date_is", TODAY)]}),
        ])),
        psec("How to read this dashboard", "", "Info", [
            text(0, 0, 24, 14, "",
                 "The tiles count live and a click opens the list behind the number. **Needs attention** "
                 "collects the limits from several tables: overdue returns, expired inspections, unpaid "
                 "invoices, customers over their credit limit and parts to reorder. **Latest bookings** lists "
                 "the newest bookings first. The table at the bottom is the yard's day: "
                 "every machine that leaves or comes back today."),
        ], collapsed=True),
    ])

    # ---------------------------------------------------------------- P2 Today in the yard
    card = card_lines({"photoFieldId": f(B, "Machine photo"), "cardSize": "M", "recordLayoutId": RL_DEFAULT_ID,
            "allowEnlarge": True, "slot1FieldId": f(B, "Equipment"),
            "slot2Fields": cells(f(B, "Customer"), f(B, "Number"), f(B, "Transport"))})
    out_today = data_widget(10, 0, 14, 24, T[B], "gallery", dict(card, title="Going out today", titleMode="visible", headingSize="sm", cardActions={
        "left": None, "buttons": True,
        "right": {"type": "form", "tableId": str(T[HO]), "formId": FORM_HANDOVER, "label": "Hand over",
                  "icon": "ArrowRightLeft"}}),
        name="Going out today", record_layout_id=RL_DEFAULT_ID,
        dev_filter=filters(c(B, "From", "Date", "date_is", TODAY), c(B, "Status", "SingleSelect", "equal", "Reserved")))
    back = card_lines({"photoFieldId": f(HO, "Machine photo"), "cardSize": "M", "recordLayoutId": RL_DEFAULT_ID,
            "allowEnlarge": True, "slot1FieldId": f(HO, "Machine"),
            "slot2Fields": cells(f(HO, "Customer"), f(HO, "Document"), f(HO, "Due back"))})
    back_today = data_widget(0, 24, 24, 22, T[HO], "gallery", dict(back, title="Coming back today", titleMode="visible", headingSize="sm", cardActions={
        "left": None, "buttons": True,
        "right": {"type": "open", "recordLayoutId": S5.RL_TAKEBACK, "label": "Take back", "icon": "Undo2"}}),
        name="Coming back today", record_layout_id=RL_DEFAULT_ID,
        dev_filter=filters(c(HO, "Due back", "FormulaDate", "date_is", TODAY), c(HO, "Returned on", "Date", "empty")))
    PG["nf_yard"] = mkpage("nf_yard", [
        psec("Today in the yard", "Scan a machine, hand over what goes out, take back what returns",
             "ScanBarcode", [
                 {"id": wid(), "type": "scanner", "x": 0, "y": 0, "w": 10, "h": 24, "config": {
                     "title": "Scan a machine", "titleMode": "visible", "tableId": str(T[E]),
                     "codeFieldId": f(E, "Code"), "labelFieldId": f(E, "Name"), "onHit": "open",
                     "allowAppend": False, "recordLayoutId": RL_DEFAULT_ID}},
                 out_today, back_today]),
        psec("Where is what", "Machines by category and yard; drag a card to move it", "LayoutGrid", [
            {"id": wid(), "type": "matrix", "x": 0, "y": 0, "w": 24, "h": 30, "config": {
                "title": "Where is what", "titleMode": "hidden", "tableId": str(T[E]),
                "rowFieldId": f(E, "Category"), "colFieldId": f(E, "Yard"), "labelFieldId": f(E, "Name"),
                "allowDragEdit": True, "showEmpty": False, "recordLayoutId": RL_DEFAULT_ID,
                "colorRules": {"backgroundField": est, "background": [], "leftBorder": []}}}]),
        psec("Yard plan", "North yard on the left, South yard on the right", "Map", [
            {"id": wid(), "type": "image", "x": 0, "y": 0, "w": 24, "h": 34, "config": {
                "srcMode": "upload", "fileName": plan_name, "mimeType": "image/jpeg", "fit": "contain",
                "align": "center", "alt": "Plan of the North yard and the South yard", "titleMode": "hidden"}}]),
    ])

    # ---------------------------------------------------------------- P3 My day
    SW, SO = "Service work", "Service orders"
    mine = lambda tbl: filters(S4.me_or_stand_in(f, tbl, "Mechanic", "Mechanic stand-in"))   # noqa: E731
    so_tabs = tabs_cfg([(k, lbl, icon, [c(SO, "Status", "SingleSelect", "equal", lbl)])
                        for k, lbl, icon in (("t_plan", "Planned", "CalendarClock"),
                                             ("t_run", "In progress", "Play"),
                                             ("t_wait", "Waiting for parts", "PackageSearch"))])
    so_cards = data_widget(0, 0, 24, 24, T[SO], "gallery", card_lines(dict(so_tabs, **{
        "photoFieldId": f(SO, "Equipment photo"), "cardSize": "S", "recordLayoutId": RL_DEFAULT_ID, "allowEnlarge": True,
        "slot1FieldId": f(SO, "Order"),
        "slot2Fields": cells(f(SO, "Equipment"), f(SO, "Kind"), f(SO, "Planned date"), f(SO, "Status"))})),
        name="My open orders", record_layout_id=RL_DEFAULT_ID,
        dev_filter=filters(S4.me_or_stand_in(f, SO, "Mechanic", "Mechanic stand-in"),
                           c(SO, "Status", "SingleSelect", "not_equal", "Done")))
    me = data_widget(0, 0, 24, 10, T["Employees"], "record_detail", {"recordLayoutId": RL_DEFAULT_ID},
                     name="Me", dev_filter=S4.me_employee(f))
    me["config"] = {"_initViewType": "record_detail"}
    PG["nf_myday"] = mkpage("nf_myday", [
        psec("My work time", "Start the timer on an order; today's entries are listed under it", "Timer", [
            {"id": wid(), "type": "timer", "x": 0, "y": 0, "w": 24, "h": 26, "config": {
                "title": "My work time", "titleMode": "hidden", "tableId": str(T[SW]),
                "startFieldId": f(SW, "Start"), "endFieldId": f(SW, "End"),
                "durationFieldId": f(SW, "Duration"), "noteFieldId": f(SW, "Note"),
                "linkFieldId": f(SW, "Service order"), "showToday": True, "recordLayoutId": RL_DEFAULT_ID,
                "filters": mine(SW),
                "colorRules": {"background": [], "leftBorder": [], "backgroundField": f(SW, "Kind"),
                               "leftBorderField": None}}}]),
        psec("My open orders", "", "Wrench", [so_cards]),
        psec("Me", "", "UserRound", [me], collapsed=True),
    ])

    # ---------------------------------------------------------------- P4 My route
    D = "Deliveries"
    dl_today = filters(c(D, "Date", "Date", "date_is", TODAY),
                       S4.me_or_stand_in(f, D, "Driver", "Driver stand-in"))
    route = data_widget(0, 0, 24, 38, T[D], "route", {
        "locationFieldId": f(D, "Site address"), "labelFieldId": f(D, "Delivery no."),
        "start": json.dumps(DEPOT, ensure_ascii=False), "endMode": "same", "strategy": "time",
        "orderFieldId": f(D, "Stop order"), "recordLayoutId": RL_DEFAULT_ID},
        name="Today's stops", record_layout_id=RL_DEFAULT_ID, dev_filter=dl_today,
        sort=[{"id": f(D, "Stop order"), "desc": False}])
    stops = data_widget(0, 0, 24, 24, T[D], "gallery", card_lines({     # cards, not a list: a phone must show the whole address
        "slot1FieldId": f(D, "Customer"), "cardSize": "M",
        "slot2Fields": cells(f(D, "Delivery no."), f(D, "Kind"), f(D, "Time window"), f(D, "Site address"),
                             f(D, "Status")),
        "photoFieldId": f(D, "Proof photo"), "allowEnlarge": True, "recordLayoutId": RL_DEFAULT_ID,
        "cardActions": {"buttons": True,
                        "left": {"type": "open", "recordLayoutId": S5.RL_ONWAY,
                                 "label": "On the way", "icon": "Truck"},
                        "right": {"type": "open", "recordLayoutId": S5.RL_DELIVERED,
                                  "label": "Delivered", "icon": "CheckCircle2"}}}),
        name="Stops", record_layout_id=RL_DEFAULT_ID, dev_filter=dl_today,
        sort=[{"id": f(D, "Stop order"), "desc": False}])
    PG["nf_route"] = mkpage("nf_route", [
        psec("Today's stops", "Your stops today, from the North yard and back, in stop order", "Route", [route]),
        psec("Stops", "Press On the way when you leave and Delivered at the site", "ListChecks", [stops]),
    ])

    # ---------------------------------------------------------------- P5 Bookings
    bk_cols = [f(B, x) for x in ("Number", "Machine photo", "Customer", "Equipment", "From", "To", "Days",
                                 "Value", "Transport", "Status", "Adviser")]
    bk_tabs = tabs_cfg([(k, lbl, icon, [c(B, "Status", "SingleSelect", "equal", val)])
                        for k, lbl, icon, val in (("t_res", "Reserved", "CalendarClock", "Reserved"),
                                                  ("t_out", "Out", "ArrowRightLeft", "Out"),
                                                  ("t_inv", "To invoice", "Receipt", "Returned"),
                                                  ("t_done", "Invoiced", "CheckCheck", "Invoiced"),
                                                  ("t_can", "Cancelled", "XCircle", "Cancelled"))])
    bookings = table(0, 0, 24, 34, T[B], bk_cols, "Bookings", sort=[{"id": f(B, "From"), "desc": True}],
                     tabs=bk_tabs, form=FORM_BOOKING, extra={"pdf": {"enabled": True}},
                     widths={f(B, "Number"): 130, f(B, "Machine photo"): 110, f(B, "Customer"): 300,
                             f(B, "Equipment"): 110, f(B, "From"): 110, f(B, "To"): 110, f(B, "Days"): 80,
                             f(B, "Value"): 120, f(B, "Transport"): 170, f(B, "Status"): 130, f(B, "Adviser"): 180})
    bookings["views"] += [
        view("gallery", "Cards", dict(bk_tabs, **{
            "photoFieldId": f(B, "Machine photo"), "cardSize": "M", "recordLayoutId": RL_DEFAULT_ID,
            "allowEnlarge": True, "slot1FieldId": f(B, "Number"),
            "slot2Fields": cells(f(B, "Customer"), f(B, "Equipment"), f(B, "From"), f(B, "To"), f(B, "Status"))}),
            sort=[{"id": f(B, "From"), "desc": True}]),
        view("calendar", "Calendar", dict(bk_tabs, **{
            "dateFieldId": f(B, "From"), "dateFieldLabel": "From", "endFieldId": f(B, "To"),
            "titleFieldId": f(B, "Customer"), "titleFieldLabel": "Customer",
            "labelImageFieldId": f(B, "Machine photo"), "labelImageSide": "left",
            "defaultWeekendMode": "collapse", "eventSize": "M", "size": "auto",
            "recordLayoutId": RL_DEFAULT_ID,
            "colorRules": {"backgroundField": bst, "background": [], "leftBorder": []}}))]
    bookings["viewAccess"] = {"enabledTypes": ["table", "gallery", "calendar"],
                              "defaultViewId": bookings["views"][0]["viewId"], "allowUserSwitch": True}
    PG["nf_bookings"] = mkpage("nf_bookings", [
        psec("Bookings", "Every hire, past and planned; New booking opens the form", "CalendarClock", [bookings])])

    # ---------------------------------------------------------------- P6 Booking board
    board = data_widget(0, 0, 24, 36, T[B], "kanban", {
        "stackFieldId": bst, "hiddenColumns": [F.option_id(B, "Status", "Cancelled")],
        "showUncategorized": False, "cardSize": "S", "autoHeight": True,
        "photoFieldId": f(B, "Machine photo"), "slot1FieldId": f(B, "Customer"),
        "slot2Fields": cells(f(B, "Equipment"), f(B, "From"), f(B, "To")),      # a 4th one is cut
        "allowDrag": True, "allowEnlarge": True, "allowUserSearch": True, "userFilterButton": True,
        "recordLayoutId": RL_DEFAULT_ID},
        name="Booking board", record_layout_id=RL_DEFAULT_ID,
        sort=[{"id": f(B, "From"), "desc": False}],
        dev_filter=filters(c(B, "From", "Date", "date_is_on_or_after", "days_ago::14"),
                           c(B, "From", "Date", "date_is_on_or_before", "days_from_now::28")))
    PG["nf_board"] = mkpage("nf_board", [
        psec("Booking board", "Two weeks back, four weeks ahead; drag a card to change its status",
             "KanbanSquare", [board])])

    # ---------------------------------------------------------------- P7 Fleet planner
    color_bst = {"backgroundField": bst, "background": [], "leftBorder": []}
    PG["nf_planner"] = mkpage("nf_planner", [
        psec("Machines × days", "Drag a bar to move a booking or give it to another machine", "CalendarRange", [
            {"id": wid(), "type": "scheduler", "x": 0, "y": 0, "w": 24, "h": 36, "config": {
                "title": "Machines × days", "titleMode": "hidden", "tableId": str(T[B]),
                "resourceFieldId": f(B, "Equipment"), "startFieldId": f(B, "From"), "endFieldId": f(B, "To"),
                "labelFieldId": f(B, "Customer"), "scale": "week", "allowDragEdit": True,
                "showUnassigned": True, "allowOpenRecord": True, "recordLayoutId": RL_DEFAULT_ID,
                "colorRules": color_bst,
                "filters": filters(c(B, "Status", "SingleSelect", "not_equal", "Cancelled"))}}]),
        psec("Drivers this week", "Deliveries and pickups per driver", "Truck", [
            data_widget(0, 0, 24, 22, T[D], "scheduler", {
                "resourceFieldId": f(D, "Driver"), "startFieldId": f(D, "Date"), "endFieldId": f(D, "Date"),
                "labelFieldId": f(D, "Delivery no."), "scale": "week", "allowDragEdit": False,
                "showUnassigned": False, "recordLayoutId": RL_DEFAULT_ID,
                "colorRules": {"backgroundField": f(D, "Kind"), "background": [], "leftBorder": []}},
                name="Drivers this week", record_layout_id=RL_DEFAULT_ID)]),
        psec("Bookings by machine", "The same bookings as a timeline, month zoom", "GanttChart", [
            data_widget(0, 0, 24, 32, T[B], "timeline", {
                "startFieldId": f(B, "From"), "endFieldId": f(B, "To"), "groupFieldId": f(B, "Equipment"),
                "labelFieldId": f(B, "Customer"), "zoom": "month", "rowHeight": "M", "allowOpenRecord": True,
                "colorRules": dict(color_bst, backgroundFieldLabel="Status")},
                name="Bookings by machine", record_layout_id=RL_DEFAULT_ID,
                dev_filter=filters(c(B, "Status", "SingleSelect", "not_equal", "Cancelled")))], collapsed=True),
    ])

    # ---------------------------------------------------------------- P8 Take a booking
    disc = "if(field('Days') >= 15, 20, if(field('Days') >= 5, 10, 0))"
    PG["nf_take"] = mkpage("nf_take", [
        psec("Take a booking", "Step by step: customer, machine and dates, transport, summary", "ClipboardPlus", [
            {"id": wid(), "type": "wizard", "x": 0, "y": 0, "w": 14, "h": 36, "config": {
                "title": "New booking", "titleMode": "visible", "tableId": str(T[B]), "formId": FORM_WIZARD}},
            {"id": wid(), "type": "calculator", "x": 14, "y": 0, "w": 10, "h": 36, "config": {
                "title": "Hire quote", "titleMode": "visible",
                "description": "Same rules as a booking: 10 % off from 5 days, 20 % from 15 days.",
                "inputs": [
                    {"key": "rate", "label": "Daily rate", "kind": "number", "default": 320, "min": 0},
                    {"key": "days", "label": "Days", "kind": "number", "default": 7, "min": 1, "step": 1},
                    {"key": "trans", "label": "Transport", "kind": "select", "options": [
                        {"value": "0", "label": "Customer collects"}, {"value": "95", "label": "Delivery"},
                        {"value": "190", "label": "Delivery and pickup"}]},
                    {"key": "dep", "label": "Deposit", "kind": "number", "default": 1500, "min": 0}],
                "outputs": [
                    {"key": "disc", "label": "Discount %", "formula": disc, "suffix": "%", "decimals": 0},
                    {"key": "net", "label": "Net", "formula":
                     "round(field('Daily rate') * field('Days') * (1 - field('Discount %') / 100), 2) + field('Transport')",
                     "prefix": "€", "decimals": 2, "separator": "COMMA_PERIOD"},
                    {"key": "vat", "label": "VAT 19 %", "formula": "round(field('Net') * 0.19, 2)",
                     "prefix": "€", "decimals": 2, "separator": "COMMA_PERIOD"},
                    {"key": "gross", "label": "Gross", "formula": "field('Net') + field('VAT 19 %')",
                     "prefix": "€", "decimals": 2, "separator": "COMMA_PERIOD"},
                    {"key": "pay", "label": "To pay at hand-over", "formula": "field('Gross') + field('Deposit')",
                     "prefix": "€", "decimals": 2, "separator": "COMMA_PERIOD"}]}}])])

    # ---------------------------------------------------------------- P9 Enquiries
    en_cols = [f(EN, x) for x in ("Enquiry", "Received on", "Company", "Contact name", "Category wanted",
                                  "From", "To", "Source", "Status")]
    en_tabs = tabs_cfg([(k, v, icon, [c(EN, "Status", "SingleSelect", "equal", v)])
                        for k, v, icon in (("t_new", "New", "Inbox"), ("t_q", "Quoted", "FileText"),
                                           ("t_won", "Won", "Trophy"), ("t_lost", "Lost", "XCircle"))])
    PG["nf_enquiries"] = mkpage("nf_enquiries", [
        psec("Enquiries", "From the web form, the phone and email", "Inbox", [
            stat(0, 0, T[EN], "New", "Waiting for a quote", [c(EN, "Status", "SingleSelect", "equal", "New")],
                 RULES_ZERO_GOOD),
            stat(6, 0, T[EN], "Quoted", "Offer sent, no answer yet",
                 [c(EN, "Status", "SingleSelect", "equal", "Quoted")], RULES_NEUTRAL),
            stat(12, 0, T[EN], "Won this month", "Quoted this month and won",
                 [c(EN, "Status", "SingleSelect", "equal", "Won"),
                  c(EN, "Quoted on", "Date", "date_is", "this_month")], RULES_GREEN),
            stat(18, 0, T[EN], "Won, 12 months", "Enquiries that became a booking",
                 [c(EN, "Status", "SingleSelect", "equal", "Won")], RULES_GREEN),
            # Not a funnel: an enquiry has ONE status, and most are already won, so the stages grow.
            S4.axis(chart(0, 8, 10, 22, T[EN], "bar", "Enquiries by status", f(EN, "Status"), "Status",
                          orientation="horizontal", legend="none"), sort="options"),
            table(10, 8, 14, 22, T[EN], en_cols, "Enquiries", sort=[{"id": f(EN, "Received on"), "desc": True}],
                  tabs=en_tabs)])])

    # ---------------------------------------------------------------- P10 Fleet
    eq_cols = [f(E, x) for x in ("Inventory number", "Photo", "Name", "Category", "Yard", "State", "Daily rate",
                                 "Hour meter", "Hours to next service", "Utilisation 12 m",
                                 "Inspection valid until", "Free next week")]
    eq_tabs = tabs_cfg([(k, v, icon, [c(E, "State", "SingleSelect", "equal", v)])
                        for k, v, icon in (("t_av", "Available", "CircleCheck"), ("t_rent", "Rented", "Truck"),
                                           ("t_srv", "In service", "Wrench"))])
    fleet = table(0, 0, 24, 40, T[E], eq_cols, "Fleet", sort=[{"id": f(E, "Inventory number"), "desc": False}],
                  group=[{"fieldId": f(E, "Category"), "fieldName": "Category", "desc": False}],
                  tabs=eq_tabs, widths={f(E, k): w for k, w in (
                      ("Inventory number", 120), ("Photo", 80), ("Name", 200), ("Category", 140), ("Yard", 110),
                      ("State", 110), ("Daily rate", 110), ("Hour meter", 110), ("Hours to next service", 150),
                      ("Utilisation 12 m", 150), ("Inspection valid until", 160), ("Free next week", 130))},
                  extra={"rowHeight": 1, "fieldFormats": {
                      f(E, "Hours to next service"): {"progressMode": "barValue"},
                      f(E, "Utilisation 12 m"): {"progressMode": "barValue"}}})
    gal = view("gallery", "Gallery", dict(eq_tabs, **{
        "photoFieldId": f(E, "Photo"), "cardSize": "M", "recordLayoutId": RL_DEFAULT_ID, "allowEnlarge": True,
        "allowUserSearch": True, "userFilterButton": True, "slot1FieldId": f(E, "Name"),
        "slot2Fields": cells(f(E, "Inventory number"), f(E, "State"), f(E, "Daily rate"))}),
        sort=[{"id": f(E, "Inventory number"), "desc": False}])
    tree = view("tree", "Sets", {"parentFieldId": f(E, "Part of set"), "slot1FieldId": f(E, "Name"),
                                 "slot2Fields": cells(f(E, "Inventory number"), est), "extraFieldId": est,
                                 "rowHeight": 2, "startOpen": "roots", "showCounts": True,
                                 "recordLayoutId": RL_DEFAULT_ID})
    fleet["views"] += [gal, tree]
    fleet["viewAccess"] = {"enabledTypes": ["gallery", "table", "tree"], "defaultViewId": gal["viewId"],
                           "allowUserSwitch": True}
    PG["nf_fleet"] = mkpage("nf_fleet", [
        psec("Fleet", "48 machines and 10 attachments; switch to the table for meters and inspections",
             "Truck", [fleet])])

    # ---------------------------------------------------------------- P11 Fleet structure
    PG["nf_structure"] = mkpage("nf_structure", [
        psec("Fleet structure", "Sets and states at a glance", "Network", [
            {"id": wid(), "type": "tree", "x": 0, "y": 0, "w": 10, "h": 32, "config": {
                "title": "Machines and attachments", "titleMode": "visible", "tableId": str(T[E]),
                "parentFieldId": f(E, "Part of set"), "slot1FieldId": f(E, "Name"), "extraFieldId": est,
                "slot2Fields": cells(f(E, "Inventory number"), est), "rowHeight": 2,
                "startOpen": "roots", "showCounts": True, "autoHeight": False, "heightCap": 440,
                "recordLayoutId": RL_DEFAULT_ID}},
            {"id": wid(), "type": "matrix", "x": 10, "y": 0, "w": 14, "h": 32, "config": {
                "title": "Category × state", "titleMode": "visible", "tableId": str(T[E]),
                "rowFieldId": f(E, "Category"), "colFieldId": est, "labelFieldId": f(E, "Name"),
                "allowDragEdit": False, "showEmpty": False, "recordLayoutId": RL_DEFAULT_ID}},
            chart(0, 32, 12, 22, T[E], "bar", "Fleet by category and state", f(E, "Category"), "Category",
                  group={"fieldId": est, "fieldLabel": "State"}, stacking="standard"),
            chart(12, 32, 12, 22, T[E], "scatter", "Revenue by machine hours", f(E, "Hour meter"), "Hour meter",
                  "sum", f(E, "Revenue 12 m"), "Revenue 12 m",
                  group={"fieldId": f(E, "Category"), "fieldLabel": "Category"}, colors=CATEGORY_COLORS,
                  filters=filters(c(E, "Hour meter", "FormulaNumber", "higher_than", "0")))])])

    # ---------------------------------------------------------------- P12 Hand-overs
    ho_tabs = tabs_cfg([
        ("t_out", "Out now", "ArrowRightLeft", [c(HO, "Returned on", "Date", "empty")]),
        ("t_over", "Overdue", "AlarmClock", [c(HO, "Overdue", "FormulaBoolean", "boolean", "1")]),
        ("t_week", "Returned this week", "Undo2", [c(HO, "Returned on", "Date", "date_is", "this_week")]),
        ("t_dmg", "Damage", "TriangleAlert", [c(HO, "Condition on return", "SingleSelect", "not_empty"),
                                              c(HO, "Condition on return", "SingleSelect", "not_equal",
                                                "No remarks")])], default="t_out")
    PG["nf_handovers"] = mkpage("nf_handovers", [
        psec("Hand-overs", "Every protocol: what went out, what came back and in what state", "ArrowRightLeft", [
            {"id": wid(), "type": "master_detail", "x": 0, "y": 0, "w": 24, "h": 48, "config": {
                "recordLayoutId": RL_DEFAULT_ID,
                "envelope": {"_v": 2, "type": "data",
                             "shared": {"databaseId": "baserow", "tableId": str(T[HO]),
                                        "developerFilter": filters(), "permissions": {}},
                             "views": [{"viewId": "default", "name": "Hand-overs", "type": "list",
                                        "userFilter": {}, "visibleFields": [],
                                        "sort": [{"id": f(HO, "Handed over on"), "desc": True}], "group": [],
                                        "typeConfig": dict(ho_tabs, **{
                                            "slot1FieldId": f(HO, "Document"),
                                            # the last one gives way, so it is the long one
                                            "slot2Fields": cells(f(HO, "Equipment"), f(HO, "Handed over on"),
                                                                 f(HO, "Customer")),
                                            "allowUserSearch": True, "allowUserSort": True,
                                            "userFilterButton": True,
                                            "recordLayoutId": RL_DEFAULT_ID})}],
                             "viewAccess": {"enabledTypes": ["list"], "defaultViewId": "default",
                                            "allowUserSwitch": False}}}}])])

    # ---------------------------------------------------------------- P13 Labels
    labels = table(0, 8, 24, 36, T[E], [f(E, x) for x in ("Code", "Inventory number", "Name", "Category", "Yard")],
                   "Machines for labels", sort=[{"id": f(E, "Inventory number"), "desc": False}],
                   extra={"rowHeight": 2, "pdf": label_pdf(f(E, "Code"), "Code", "qr")},
                   widths={f(E, "Code"): 130, f(E, "Name"): 300},
                   codes={f(E, "Code"): "qr"})
    PG["nf_labels"] = mkpage("nf_labels", [
        psec("Labels", "QR labels for the machines", "QrCode", [
            text(0, 0, 24, 8, "", "Select machines and press the printer: one label per machine. "
                                  "The QR code is what **Scan a machine** in the yard reads."),
            labels])])
    return PG


PAGES = {
    "dashboard": ("nf_dashboard", "Dashboard", "LayoutDashboard", [OFFICE, VISITOR]),
    "yard": ("nf_yard", "Today in the yard", "ScanBarcode", [OFFICE, YARD, VISITOR]),
    "myday": ("nf_myday", "My day", "Timer", [MECH, VISITOR]),
    "route": ("nf_route", "My route", "Route", [DRIVER, VISITOR]),
    "bookings": ("nf_bookings", "Bookings", "CalendarClock", [OFFICE, YARD, VISITOR]),
    "board": ("nf_board", "Booking board", "KanbanSquare", [OFFICE, VISITOR]),
    "planner": ("nf_planner", "Fleet planner", "CalendarRange", [OFFICE, VISITOR]),
    "take": ("nf_take", "Take a booking", "ClipboardPlus", [OFFICE, VISITOR]),
    "enquiries": ("nf_enquiries", "Enquiries", "Inbox", [OFFICE, VISITOR]),
    "fleet": ("nf_fleet", "Fleet", "Truck", [OFFICE, YARD, MECH, VISITOR]),
    "structure": ("nf_structure", "Fleet structure", "Network", [OFFICE, YARD, MECH, VISITOR]),
    "handovers": ("nf_handovers", "Hand-overs", "ArrowRightLeft", [OFFICE, YARD, VISITOR]),
    "labels": ("nf_labels", "Labels", "QrCode", [OFFICE, YARD, VISITOR]),
}
# Section order decides each role's landing page: the panel opens the FIRST page a role
# may see (App.jsx FirstPageRedirect; there is no per-role home setting). Office ->
# Dashboard, Yard -> Today in the yard, Mechanic -> My day, Driver -> My route.
SECTIONS = [
    ("start", "Start", "Home", ["dashboard", "yard", "myday", "route"]),
    ("rental", "Rental", "CalendarClock", ["bookings", "board", "planner", "take", "enquiries"]),
    ("fleet", "Fleet", "Truck", ["fleet", "structure", "handovers", "labels"]),
]


def sidebar(cfg):
    import seed_demo_northfield_s4 as S4
    allp = dict(PAGES, **S4.PAGES)
    files = sidebar_files({k: v[:3] for k, v in allp.items()}, SECTIONS + S4.SECTIONS, cfg.palette,
                          cfg.sidebar_tone)
    for sec in files["full_config.json"]["sections"]:
        for sub in sec["subs"]:
            key = next(k for k, v in allp.items() if v[0] == sub["id"])
            sub["visibleTo"] = list(allp[key][3]) or None
            if sub["id"] in S4.OWNER_ONLY:
                sub["ownerOnly"] = True
    return files


# --------------------------------------------------------------- schema bits ---

def iso_dates(T):
    """Dates show ISO (YYYY-MM-DD) everywhere: it is the Baserow field's own format."""
    n = 0
    for tid in T.values():
        for fd in table_fields(tid):
            fmt_ok = fd.get("date_format") in (None, "ISO")
            if fd["type"] in ("date", "created_on", "last_modified") and not fmt_ok:
                _br_j(f"/api/database/fields/{fd['id']}/", "PATCH", {"date_format": "ISO"})
                n += 1
            elif fd["type"] == "formula" and fd.get("formula_type") == "date" and not fmt_ok:
                _br_j(f"/api/database/fields/{fd['id']}/", "PATCH",
                      {"type": "formula", "formula": fd["formula"], "date_format": "ISO"})
                n += 1
            elif fd["type"] == "lookup" and fd.get("array_formula_type") == "date" and not fmt_ok:
                _br_j(f"/api/database/fields/{fd['id']}/", "PATCH", {"date_format": "ISO"})
                n += 1
    print(f"  -> {n} date field(s) switched to ISO")


def read_only(tenant, T, F):
    """Yard reads bookings without editing them, a mechanic reads the fleet (APP_MAP 3)."""
    import seed_demo_northfield_s4 as S4
    for table, roles in [("Bookings", [OFFICE, VISITOR]), ("Equipment", [OFFICE, YARD, VISITOR])] + \
            list(S4.WORKSHOP_EDIT.items()):
        meta = {}
        for fd in table_fields(T[table]):
            if fd.get("read_only") or fd["type"] in ("formula", "lookup", "count", "rollup", "autonumber",
                                                    "created_on", "last_modified"):
                continue
            meta["field_%d" % fd["id"]] = {"editRoles": roles}
        H.write_field_meta(tenant, T[table], meta)


def build_and_write(cfg, T):
    """Pages, sidebar, record cards and forms of S3 and S4 -- the schema additions of S4
    first (pages name their fields), then every page and card built fully before any
    configuration is written, so a refusal leaves the configuration as it was."""
    import seed_demo_northfield_s4 as S4
    import seed_demo_northfield_s5 as S5
    import seed_demo_ux_fields as gallery
    from backend import tenant_manager as tm
    app_id = int(tm.get_tenant(cfg.tenant_id).get("baserow_app_id"))
    gctx = {"cfg": cfg, "app_id": app_id, "T": {"kli": T["Customers"], "rez": T["Bookings"]},
            "F": {"rez": {"Days": Fields(T).ids["Bookings"]["Days"]},
                  "kli": {"City": Fields(T).ids["Customers"]["City"]}},
            "LAYOUTS": {}, "PG": {}, "PAGES": {}, "SECTIONS": []}
    gallery.NAME = "Field gallery"
    gallery.add_field_examples(gctx, H)        # writes its own role labels: before ours
    save_tenant_roles(cfg.tenant_id, {"role%d" % (i + 1): {"label": lbl, "active": True}
                                      for i, lbl in enumerate(ROLE_LABELS)})
    S4.extra_schema(app_id, T, cfg.demo_login_email)
    S5.helper_fields(T)
    S4.money(T)
    S4.units(T)
    S4.price_sight(cfg, T)
    iso_dates(T)
    F = Fields(T)
    with open(os.path.join(H.PHOTO_DIR, "northfield-logo.png"), "rb") as fh:
        logo = H.upload_png("northfield-logo.png", fh.read())
    with open(os.path.join(H.PHOTO_DIR, "yard-plan.jpg"), "rb") as fh:
        plan = H.upload_file("yard-plan.jpg", fh.read(), "image/jpeg")
    PG = pages(T, F, logo, plan)
    PG.update(S4.pages(T, F))
    PG.update(gctx["PG"])
    LAY = layouts(T, F)
    LAY.update(S4.layouts(T, F))
    S5.extend_layouts(LAY, T, F)
    LAY.update(gctx["LAYOUTS"])
    FORMS = forms(T, F)
    FORMS.update(S4.forms(T, F))
    FORMS.update(S5.enquiry_form(T, F))
    fill_stat_lists(PG)
    read_only(cfg.tenant_id, T, F)
    card_headers(LAY, T, F)
    write_record_layouts(cfg, LAY)
    write_record_forms(cfg, FORMS)
    PG["nf_enquiries"]["views"][0]["sections"].append(      # the link needs the form on disk
        S5.enquiry_link_section(S5.public_link(cfg, T)))
    write_configs(cfg, PG, sidebar(cfg))
    S4.role_logins(cfg)
    print(f"  -> S3-S5: {len(PG)} pages, {len(LAY)} record cards, {sum(len(x['forms']) for x in FORMS.values())} forms")
    return PG


def main():
    import seed_demo_northfield as N
    import seed_demo_northfield_s5 as S5
    from demo_seed_kit import ensure_tenant
    from backend import tenant_manager as tm
    cfg = N.CFG
    app_id, users_tid, _u, _o = ensure_tenant(cfg)
    T = N.domain_tables(app_id, users_tid)
    T.pop("Field gallery", None)
    S5.stop(cfg, T)
    build_and_write(cfg, T)
    S5.start(cfg, T, Fields(T))
    tm.invalidate_tenant_cache()
    print("PAGES DONE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
