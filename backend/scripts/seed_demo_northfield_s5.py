# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/seed_demo_northfield_s5.py -- T2396 S5: what the rental demo DOES.

Automations A1-A7, the table webhook, the PDF documents, the labels, the public
enquiry form and the AI company profile (_t2396/APP_MAP.md sections 5 and 7).
seed_demo_northfield_pages.build_and_write() calls helper_fields / extend_layouts /
enquiry_form / public_link; the seed calls stop() before it empties a table and
start() after the rows are in, so 2,000 seeded hand-overs never run an automation.

FILMS ONLY. A step that leaves the tenant, or that costs AI credits, exists for the
films and must not exist in a public demo (APP_MAP 7). Every such part is named in
FILMS_ONLY and skipped when the tenant's `films` attribute is False (seed_demo_public.py).

NOTHING REACHES A REAL ADDRESS. HTTP goes to the demo receiver only, an n8n workflow
on our own machine that logs and answers {"ok": true}; its address is read from
DEMO_RECEIVER.txt next to the tenant data on the serving host (not in git: it is an
open address). No file = the HTTP parts are left out, with a line saying so. Mail goes
to .example addresses, which router_automation_email records as simulated.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.realpath(__file__)))))
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

from demo_seed_kit import RL_DEFAULT_ID, record_form, table_fields       # noqa: E402
from seed_demo_northfield import computed                                # noqa: E402
from seed_demo_northfield_pages import btn, csec, fsec, psec, set_values, text   # noqa: E402

from backend import recordlayout_schema as rls                           # noqa: E402
from backend import tenant_manager as tm                                 # noqa: E402
from backend import tenant_paths as tp                                   # noqa: E402
from backend.automation_integration_guard import owner_gets_failures     # noqa: E402
from backend.baserow_admin import _br_j                                  # noqa: E402

RL_TAKEBACK = "rl_takeback"
RL_ONWAY = "rl_onway"
RL_DELIVERED = "rl_delivered"
FORM_ENQUIRY = "fm_enquiry"
OFFICE_MAIL = "office@northfield.example"
RECEIVER_FILE = "DEMO_RECEIVER.txt"
TIMEZONE = "Europe/Berlin"
PAYMENT_DAYS = 14
AI_DAILY_CALLS = 40

A1, A2, A3, A4, A5, A6, A7 = (
    "Hand-over done", "Machine back", "Invoice the hire", "Service due", "Overdue invoices",
    "Tell the customer", "Enquiry received")
WEBHOOK = "Bookings changed → accounting"
AI_PROFILE = "AI company profile"
A7_MAIL = "Enquiry received: mail to the office"
FILMS_ONLY = {A6, A7_MAIL, WEBHOOK, AI_PROFILE}


def wanted(cfg, part):
    return part not in FILMS_ONLY or getattr(cfg, "films", True)


def receiver(tenant_id):
    try:
        with open(os.path.join(tp.tenant_data_root(tenant_id), RECEIVER_FILE), encoding="utf-8") as fh:
            return fh.read().strip()
    except FileNotFoundError:
        return ""


# --------------------------------------------------------------- schema ---

def _auto(prefix):
    return {"type": "formula", "formula":
            f"concat('{prefix}-', totext(year(today())), '-', right(concat('0000', totext(field('No.'))), 4))"}


def _txt(through, target):
    return {"type": "formula", "formula": f"join(totext(lookup('{through}', '{target}')), ', ')"}


def helper_fields(T):
    """What the automations read. An automation step cannot count, look up or build a
    number, so the table does it and the step only copies."""
    kind, status = "totext(field('Kind'))", "totext(field('Status'))"
    monday = "(today() + date_interval(concat(totext(%d - tonumber(datetime_format(today(), 'ID'))), ' days')))"
    computed(T["Bookings"], [
        ("Next week", {"type": "formula", "formula":          # 1 = keeps its machine busy next Monday to Sunday
                       f"if(and(or({status} = 'Reserved', {status} = 'Out'), and(field('From') < {monday % 15}, "
                       f"field('To') >= {monday % 8})), 1, 0)"}),
        ("Contact email", _txt("Ordered by", "Email")), ("Contact name", _txt("Ordered by", "Full name")),
        ("Machine", _txt("Equipment", "Name")),
        ("Invoice count", {"type": "formula", "formula": "count(field('Invoices'))"})])
    computed(T["Handovers"], [
        ("Auto number", _auto("HO")), ("Booking status", _txt("Booking", "Status")),
        ("Due back", {"type": "formula", "formula": "max(lookup('Booking', 'To'))"}),
        ("Machine photo", {"type": "lookup", "through_field_name": "Booking", "target_field_name": "Machine photo"}),
        ("Machine", _txt("Booking", "Machine")), ("Contact email", _txt("Booking", "Contact email")),
        ("Contact name", _txt("Booking", "Contact name"))])
    computed(T["Invoices"], [
        ("Auto number", _auto("INV")),
        ("Past due", {"type": "formula", "formula": f"and({status} = 'Issued', field('Payment due') < today())"})])
    computed(T["Service orders"], [
        ("Auto number", _auto("SO")),
        ("Open interval", {"type": "formula", "formula":
                           f"if(and({kind} = 'Interval service', {status} != 'Done'), 1, 0)"})])
    computed(T["Equipment"], [
        ("Service due", {"type": "formula", "formula":
                         "and(not(isblank(field('Service interval [h]'))), and(field('Hours to next service') < 25, "
                         "sum(lookup('Service orders', 'Open interval')) = 0))"}),
        ("Free next week", {"type": "formula", "formula":     # what "which machines are free next week?" asks for
                            "and(or(totext(field('State')) = 'Available', totext(field('State')) = 'Rented'), "
                            "sum(lookup('Bookings', 'Next week')) = 0)"})])
    computed(T["Enquiries"], [("Auto number", _auto("EQ"))])
    print("  -> S5 helper fields for the automations")


# ---------------------------------------------------------- record cards ---

def doc_pdf(title, filename):
    """The printer of a record card: the whole card with its header, as one document."""
    return {"pdf": {"enabled": True, "header": True, "orientation": "portrait", "colors": True,
                    "title": title, "filename": filename, "visibleTo": [], "ownerOnly": False}}


def _print_whole(layout, title, filename):
    layout["toolbarConfig"] = doc_pdf(title, filename)
    for sec in layout["sections"]:
        sec["header"].pop("pdf", None)
        if sec["header"].get("title") == "Change history":
            sec["header"]["print"] = False


def extend_layouts(LAY, T, F):
    """The protocol and the invoice print as whole documents; three short cards stand
    behind the card buttons Take back / On the way / Delivered."""
    HO, D, INV = "Handovers", "Deliveries", "Invoices"
    f = F
    _print_whole(LAY[T[HO]]["layouts"][0], "Hand-over protocol", "Handover {record} {today}")
    _print_whole(LAY[T[INV]]["layouts"][0], "Invoice", "Invoice {record}")

    def extra(tid, lid, name, sections):
        LAY[tid]["layouts"].append({"layoutId": lid, "name": name, "default": False, "sections": sections,
                                    "headerGrid": [], "headerWidgets": {}})

    def buttons(*b):
        return {"type": "buttons", "config": {"buttons": list(b)}}

    now = {"mode": "dynamic", "src": "now"}
    dst = f(D, "Status")
    extra(T[HO], RL_TAKEBACK, "Take back", [
        fsec(T[HO], 20, "Take back", "Undo2", "green", False, [
            ("Equipment", 12), ("Customer", 12), ("Hours out", 8), ("Fuel out", 8), ("Return due", 8),
            ("Taken back by", 24), ("Hours in", 12), ("Fuel in", 12), ("Condition on return", 24),
            ("Damage notes", 24, 8), ("Photos in", 24, 10)], F.fmap(HO)),
        csec("sec_tb_done", "Finish", "CircleCheck", "amber", False,
             [{"i": "w_btn", "x": 0, "y": 0, "w": 24, "h": 4}],
             {"w_btn": buttons(btn("b_back", "Machine is back", "Undo2", "green",
                                   set_values({f(HO, "Returned on"): now})))})])
    extra(T[D], RL_ONWAY, "On the way", [
        fsec(T[D], 20, "On the way", "Truck", "orange", False, [
            ("Customer", 12), ("Kind", 6), ("Time window", 6), ("Vehicle", 12), ("Status", 12),
            ("Site address", 24, 12)], F.fmap(D), below=[
            ("w_btn", 4, buttons(btn("b_go", "Leaving now", "Truck", "orange", set_values({dst: "On the way"}))))])])
    extra(T[D], RL_DELIVERED, "Delivered", [
        fsec(T[D], 21, "Delivered", "CheckCircle2", "green", False, [
            ("Customer", 12), ("Kind", 6), ("Status", 6), ("Proof photo", 24, 12), ("Delivered at", 12)],
            F.fmap(D), below=[
            ("w_btn", 4, buttons(btn("b_dlv", "Delivered now", "CheckCircle2", "green",
                                     set_values({dst: "Delivered", f(D, "Delivered at"): now}))))])])
    for tid in (T[HO], T[D], T[INV]):
        env = rls.normalize_record_layouts({"layouts": LAY[tid]["layouts"]}, tid)
        env["_gridRes"] = rls.GRID_RES
        env[rls.CLICK_LAYOUT_KEY] = RL_DEFAULT_ID
        errs = rls.validate_record_layouts(env)
        if errs:
            raise SystemExit("ABORT: record layout invalid: " + "; ".join(errs))
        LAY[tid] = env


def form_defaults(form, F, table, values, locked=()):
    """Defaults on a form's fields; a locked one is sent but cannot be changed."""
    names = {F(table, n): (n, v) for n, v in values.items()}
    for sec in form["sections"]:
        for w in sec["body"]["widgets"].values():
            hit = names.pop(w["config"].get("fieldId"), None)
            if not hit:
                continue
            name, v = hit
            if v in ("today", "now"):
                w["config"].update({"defaultMode": "dynamic", "dynamicSource": v})
            else:
                w["config"]["defaultValue"] = v
            if name in locked:
                w["config"]["locked"] = True
    if names:
        raise SystemExit(f"ABORT: form of {table} does not show {[n for n, _v in names.values()]}")


def enquiry_form(T, F):
    """The public 'Rental enquiry'. Source, status and day are locked: the visitor sees
    none of them as a question and cannot send another value."""
    EN = "Enquiries"
    env = record_form(T[EN], F.fmap(EN), [
        ("Who you are", [("Company", 12), ("Contact name", 12), ("Email", 12), ("Phone", 12)]),
        ("What you need", [("Category wanted", 12), ("Machine wanted", 12), ("From", 12), ("To", 12),
                           ("Message", 24, 8)]),
        ("Enquiry", [("Source", 8), ("Status", 8), ("Received on", 8)]),
    ], "Rental enquiry", required=("Contact name", "Email", "From", "To"))
    env["forms"][0].update({"formId": FORM_ENQUIRY, "submitLabel": "Send enquiry"})
    form_defaults(env["forms"][0], F, EN, {"Source": "Web form", "Status": "New", "Received on": "today"},
                  locked=("Source", "Status", "Received on"))
    errs = rls.validate_record_forms(env)
    if errs:
        raise SystemExit("ABORT: enquiry form invalid: " + "; ".join(errs))
    return {T[EN]: env}


def public_link(cfg, T):
    """One link, kept across re-seeds (a film shows its address). A new one only when the
    old one is revoked, about to expire or belongs to a table that was rebuilt."""
    from backend.pg import pg_connect
    from backend.public_form_mint import mint_link
    from backend.router_public_form import _ensure_table, _link_url
    _ensure_table()
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cur.execute("SELECT token FROM panel.form_links WHERE tenant_id=%s AND table_id=%s AND form_id=%s "
                    "AND mode='create' AND revoked_at IS NULL AND expires_at > now() + interval '30 days' "
                    "ORDER BY id DESC LIMIT 1", (cfg.tenant_id, int(T["Enquiries"]), FORM_ENQUIRY))
        row = cur.fetchone()
    finally:
        conn.close()
    if row:
        print("  -> public enquiry form: link kept")
        return _link_url(cfg.tenant_id, row[0])
    out = mint_link(cfg.tenant_id, cfg.demo_login_email, {
        "mode": "create", "tableId": T["Enquiries"], "formId": FORM_ENQUIRY, "ttlHours": 24 * 365,
        "label": "Rental enquiry"})
    print("  -> public enquiry form: new link")
    return out["url"]


def enquiry_link_section(url):
    return psec("Public form", "What a customer fills in on the website", "Link", [
        text(0, 0, 24, 8, "", f"[Open the public enquiry form]({url}). An answer lands in the table above "
                              "as a new enquiry from the web form and gets its number by itself.")])


# ---------------------------------------------------------- automations ---

def _f(expr):
    from backend.router_automation_email import _f as wire
    return wire(expr)


def _q(v):
    """A literal of the formula language."""
    return "'" + str(v).replace("\\", "\\\\").replace("'", "\\'") + "'"


def prev(node, path):
    return f"get('previous_node.{node}.{path}')"


def item(loop, path):
    return f"get('current_iteration.{loop}.item.{path}')"


def blank(expr):
    return f"is_empty(concat({expr}, ''))"


class Workflow:
    """Builds one automation the way the editor does: a node, then its service, with the
    workflow's own bot as the acting user (T206)."""

    def __init__(self, cfg, F, name):
        from backend import router_automations as ra
        self.ra, self.cfg, self.F, self.name = ra, cfg, F, name
        self.res = ra._resolve(cfg.tenant_id)
        self.id = _br_j(f"/api/automation/{self.res['app_id']}/workflows/", "POST", {"name": name})["id"]
        owner_gets_failures(_br_j, cfg.tenant_id, self.res, {"id": self.id})       # T2469, as the editor does
        self.bot = ra._wf_bot_integration(self.res, cfg.tenant_id, self.id, name)
        self.last = None

    def add(self, ntype, label, service=None, after=None, edge="", child=False):
        ref, body = after if after is not None else self.last, {"type": ntype}
        if ref is not None:                                        # the trigger has nothing before it
            body.update({"reference_node_id": ref, "position": "child" if child else "south", "output": edge})
        node = _br_j(f"/api/automation/workflow/{self.id}/nodes/", "POST", body)
        svc = dict(service or {}, type=node["service"]["type"])
        if svc["type"].startswith("local_baserow") or svc["type"] == "http_request":
            svc["integration_id"] = self.bot
        _br_j(f"/api/automation/node/{node['id']}/", "PATCH", {"label": label, "service": svc})
        self.last = node["id"]
        return node["id"]

    def fid(self, table, name):
        return self.F.ids[table][name]

    def ref(self, node, table, name, row="", tail=""):
        return prev(node, f"{row}field_{self.fid(table, name)}{tail}")

    def write(self, label, table, values, row=None, **kw):
        """Update (row given) or create; `values` are formula expressions."""
        svc = {"table_id": int(self.F.T[table]), "field_mappings": [
            {"field_id": self.fid(table, n), "enabled": True, "value": _f(v)} for n, v in values.items()]}
        if row:
            svc["row_id"] = _f(row)
        return self.add("local_baserow_update_row" if row else "local_baserow_create_row", label, svc, **kw)

    def router(self, label, edges, otherwise, **kw):
        """`edges` = [(uid, label, condition)]; what matches none of them takes `otherwise`."""
        return self.add("router", label, {"default_edge_label": otherwise, "edges": [
            {"uid": uid, "label": lbl, "order": i, "condition": _f(cond)}
            for i, (uid, lbl, cond) in enumerate(edges)]}, **kw)

    def trigger(self, event, table):
        return self.add(f"local_baserow_rows_{event}", f"{table}: row {event}",
                        {"table_id": int(self.F.T[table])})

    def daily(self, hour, minute):
        return self.add("periodic", f"Every day at {hour:02d}:{minute:02d}", {
            "interval": "DAY", "timezone": TIMEZONE, "hour": hour, "minute": minute})

    def rows_where(self, label, table, flag):
        """List the rows whose boolean helper is true, then loop over them."""
        rows = self.add("local_baserow_list_rows", label, {
            "table_id": int(self.F.T[table]), "filter_type": "AND", "search_query": _f("''"),
            "filters": [{"field": self.fid(table, flag), "type": "boolean", "value": "1",
                         "value_is_formula": False}]})
        return self.add("iterator", "For each", {"source": f"get('previous_node.{rows}')"})

    def mail(self, label, to, subject, body, **kw):
        from backend.router_automation_email import compose_email_body
        from backend.router_automation_keys import mint_key, revoke_key_by_value
        from backend.router_public_form import _base_url_for
        key, _kid, _c = mint_key(self.cfg.tenant_id, self.cfg.demo_login_email, scope="email",
                                 label=f"automation wf{self.id} {self.name}")
        try:
            return self.add("http_request", label, {
                "http_method": "POST", "url": _f(_q(_base_url_for(self.cfg.tenant_id) + "/api/automations/email")),
                "headers": [{"key": "X-Automation-Key", "value": _f(_q(key))},
                            {"key": "Content-Type", "value": _f("'application/json'")}],
                "body_type": "json", "body_content": _f(compose_email_body(to, subject, body, False))}, **kw)
        except Exception:
            revoke_key_by_value(key, self.cfg.tenant_id)      # never a live key attached to nothing
            raise

    def publish(self):
        job = _br_j(f"/api/automation/workflows/{self.id}/publish/async/", "POST")
        for _ in range(60):
            job = _br_j(f"/api/jobs/{job['id']}/")
            if job["state"] in ("finished", "failed"):
                break
            time.sleep(0.5)
        if job["state"] != "finished":
            raise SystemExit(f"ABORT: automation {self.name!r} did not publish: "
                             f"{job.get('human_readable_error') or job['state']}")
        print(f"  + automation {self.id} {self.name!r} live")


def a1_handover_done(cfg, F):
    HO, B, E = "Handovers", "Bookings", "Equipment"
    w = Workflow(cfg, F, A1)
    t = w.trigger("created", HO)
    b = w.write("Booking is out", B, {"Status": "'Out'"}, row=w.ref(t, HO, "Booking", "0.", ".0.id"))
    w.write("Machine is rented", E, {"State": "'Rented'"}, row=w.ref(b, B, "Equipment", "", ".0.id"))
    uid = "a1000000-0000-4000-8000-000000000001"
    r = w.router("Has a number?", [(uid, "No number yet", blank(w.ref(t, HO, "Document", "0.")))], "Has one")
    w.write("Number the protocol", HO, {"Document": w.ref(t, HO, "Auto number", "0.")}, row=prev(t, "0.id"),
            after=r, edge=uid)
    w.publish()


def a2_machine_back(cfg, F):
    HO, B, E, SO = "Handovers", "Bookings", "Equipment", "Service orders"
    w = Workflow(cfg, F, A2)
    t = w.trigger("updated", HO)
    back, ok = "a2000000-0000-4000-8000-000000000001", "a2000000-0000-4000-8000-000000000002"
    r = w.router("Is the machine back?", [(back, "Returned, booking still out", "and(if(%s, false, true), equal(concat(%s, ''), 'Out'))" % (
        blank(w.ref(t, HO, "Returned on", "0.")), w.ref(t, HO, "Booking status", "0.")))], "Nothing to do")
    b = w.write("Booking is returned", B, {"Status": "'Returned'"},
                row=w.ref(t, HO, "Booking", "0.", ".0.id"), after=r, edge=back)
    machine = w.ref(b, B, "Equipment", "", ".0.id")
    cond = w.ref(t, HO, "Condition on return", "0.", ".value")
    r2 = w.router("Any damage?", [(ok, "No remarks", f"or({blank(cond)}, equal(concat({cond}, ''), 'No remarks'))")],
                  "Damage")
    w.write("Machine is available", E, {"State": "'Available'"}, row=machine, after=r2, edge=ok)
    w.write("Machine goes to service", E, {"State": "'In service'"}, row=machine, after=r2)
    s = w.write("Open a damage repair", SO, {
        "Kind": "'Damage repair'", "Status": "'Planned'", "Planned date": "today()", "Equipment": machine,
        "Origin handover": prev(t, "0.id"), "Charge the customer": "true",
        "Description": "concat('Returned with ', %s, '. ', %s)" % (cond, w.ref(t, HO, "Damage notes", "0."))})
    w.write("Number the order", SO, {"Order": w.ref(s, SO, "Auto number")}, row=prev(s, "id"))
    w.publish()


def a3_invoice(cfg, F):
    B, INV = "Bookings", "Invoices"
    w = Workflow(cfg, F, A3)
    t = w.trigger("updated", B)
    uid = "a3000000-0000-4000-8000-000000000001"
    r = w.router("Needs an invoice?", [(uid, "Invoiced, no invoice yet",
                                        "and(equal(concat(%s, ''), 'Invoiced'), equal(add(%s, 0), 0))" % (
                                            w.ref(t, B, "Status", "0.", ".value"), w.ref(t, B, "Invoice count", "0.")))],
                 "Nothing to do")
    i = w.write("Create the invoice", INV, {
        "Kind": "'Hire'", "Status": "'Issued'", "Issued on": "today()",
        "Payment due": f"datetime_format(add(now(), to_duration('{PAYMENT_DAYS}d')), 'YYYY-MM-DD')",
        "Booking": prev(t, "0.id"), "Month": "datetime_format(now(), 'YYYY-MM')", "Other charges": "0"},
        after=r, edge=uid)
    w.write("Number the invoice", INV, {"Number": w.ref(i, INV, "Auto number")}, row=prev(i, "id"))
    w.publish()


def a4_service_due(cfg, F):
    E, SO = "Equipment", "Service orders"
    w = Workflow(cfg, F, A4)
    w.daily(6, 0)
    loop = w.rows_where("Machines with under 25 h left and no open service", E, "Service due")
    s = w.write("Plan the interval service", SO, {
        "Kind": "'Interval service'", "Status": "'Planned'", "Planned date": "today()",
        "Equipment": item(loop, "id"), "Hour meter": item(loop, "Hour meter"),
        "Description": "concat('Service due: ', %s, ' h left.')" % item(loop, "Hours to next service")},
        after=loop, child=True)
    w.write("Number the order", SO, {"Order": w.ref(s, SO, "Auto number")}, row=prev(s, "id"))
    w.publish()


def a5_overdue(cfg, F):
    w = Workflow(cfg, F, A5)
    w.daily(6, 15)
    loop = w.rows_where("Issued invoices past their due date", "Invoices", "Past due")
    w.write("Mark as overdue", "Invoices", {"Status": "'Overdue'"}, row=item(loop, "id"), after=loop, child=True)
    w.publish()


def a6_tell_customer(cfg, F):
    """FILMS ONLY: mail to the contact who ordered, and a call to the customer's portal."""
    HO = "Handovers"
    url = receiver(cfg.tenant_id)
    if not url:
        print(f"  - automation {A6!r} left out: no {RECEIVER_FILE} on this host")
        return
    w = Workflow(cfg, F, A6)
    t = w.trigger("created", HO)

    def v(name):
        return w.ref(t, HO, name, "0.")

    uid = "a6000000-0000-4000-8000-000000000001"
    w.add("http_request", "Tell the customer's portal", {
        "http_method": "POST", "url": _f(_q(url)),
        "headers": [{"key": "Content-Type", "value": _f("'application/json'")}],
        "body_type": "json", "body_content": _f(
            "concat('{\"event\":\"hand-over\",\"protocol\":', to_json(concat(%s, '')), ',\"machine\":', "
            "to_json(concat(%s, '')), '}')" % (v("Auto number"), v("Machine")))})
    r = w.router("Has an email?", [(uid, "Contact has an email", f"contains(concat({v('Contact email')}, ''), '@')")],
                 "No email")
    w.mail("Send email (edablo)", f"concat({v('Contact email')}, '')",
           f"concat('Your hand-over protocol: ', {v('Machine')})",
           f"concat('Hello ', {v('Contact name')}, ', your machine ', {v('Machine')}, ' is on hire from today. "
           "You will find the hand-over protocol in your customer portal. Northfield Rentals')", after=r, edge=uid)
    w.publish()


def a7_enquiry(cfg, F):
    """Numbers an enquiry that came without a number. FILMS ONLY: mail to the office first."""
    EN = "Enquiries"
    w = Workflow(cfg, F, A7)
    t = w.trigger("created", EN)
    uid = "a7000000-0000-4000-8000-000000000001"

    def v(name):
        return f"concat({w.ref(t, EN, name, '0.')}, '')"

    if wanted(cfg, A7_MAIL):
        w.mail("Tell the office", _q(OFFICE_MAIL), f"concat('New enquiry from ', {v('Contact name')})",
               f"concat({v('Contact name')}, ' (', {v('Company')}, ') asks for ', {v('Machine wanted')}, "
               f"', from ', {v('From')}, ' to ', {v('To')}, '. ', {v('Message')})")
    r = w.router("Has a number?", [(uid, "No number yet", blank(w.ref(t, EN, "Enquiry", "0.")))], "Has one")
    w.write("Number the enquiry", EN, {"Enquiry": w.ref(t, EN, "Auto number", "0.")}, row=prev(t, "0.id"),
            after=r, edge=uid)
    w.publish()


AUTOMATIONS = ((A1, a1_handover_done), (A2, a2_machine_back), (A3, a3_invoice), (A4, a4_service_due),
               (A5, a5_overdue), (A6, a6_tell_customer), (A7, a7_enquiry))


# ------------------------------------------------------------- lifecycle ---

def _automation_app(tenant_id):
    """(app, workflows) without creating anything; (None, []) when there is none."""
    prim = int(tm.get_tenant(tenant_id)["baserow_app_id"])
    ws = (_br_j(f"/api/applications/{prim}/").get("workspace") or {}).get("id")
    app = next((a for a in _br_j("/api/applications/")
                if a.get("type") == "automation" and (a.get("workspace") or {}).get("id") == ws), None)
    return app, (app or {}).get("workflows") or []


def _own_webhooks(T):
    for name, tid in T.items():
        for h in _br_j(f"/api/database/webhooks/table/{int(tid)}/") or []:
            if h.get("name") == WEBHOOK:
                yield h


def stop(cfg, T):
    """Nothing may react while a seed writes rows: our automations and webhook go (start()
    makes them afresh), somebody else's live automation is paused and named."""
    from backend import baserow_identity as bid
    from backend.automation_email_keys import collect_email_keys, revoke_collected
    if not cfg.tenant_id.startswith("demo-"):
        raise SystemExit("ABORT: only a demo-* tenant")
    ours, gone = {n for n, _b in AUTOMATIONS}, 0
    for wf in _automation_app(cfg.tenant_id)[1]:
        if wf["name"] in ours:
            keys = collect_email_keys(wf["id"])                    # before the delete: the only copy
            _br_j(f"/api/automation/workflows/{wf['id']}/", "DELETE")
            _n, failed = revoke_collected(keys, cfg.tenant_id)
            if keys is None or failed:
                print(f"  ! mail key of automation {wf['id']} may still be live")
            bid.deactivate_automation_bot(cfg.tenant_id, wf["id"])
            gone += 1
        elif wf.get("state") == "live":
            _br_j(f"/api/automation/workflows/{wf['id']}/", "PATCH", {"state": "paused"})
            print(f"  ! automation {wf['name']!r} is not the seed's: PAUSED, start it again by hand")
    hooks = list(_own_webhooks(T))
    for h in hooks:
        _br_j(f"/api/database/webhooks/{h['id']}/", "DELETE")
    print(f"  -> stopped {gone} automation(s), {len(hooks)} webhook(s)")


def webhook(cfg, T):
    """FILMS ONLY. Written to Baserow directly: the panel's webhook screen refuses our own
    hosts (webhook_url_guard), and that rule stays as it is for everybody."""
    url = receiver(cfg.tenant_id)
    if not url:
        print(f"  - webhook left out: no {RECEIVER_FILE} on this host")
        return
    _br_j(f"/api/database/webhooks/table/{int(T['Bookings'])}/", "POST", {
        "url": url, "name": WEBHOOK, "include_all_events": True, "request_method": "POST",
        "use_user_field_names": True, "headers": {}})
    print(f"  + webhook {WEBHOOK!r}")


def ai_profile(cfg):
    """FILMS ONLY. AI is off in a new tenant; the films tenant turns it on with a small daily
    ceiling, so a forgotten tab cannot run up credits."""
    from backend import ai_profile as ap
    from backend import ai_settings
    ai_settings.save(cfg.tenant_id, dict(ai_settings.load(cfg.tenant_id), enabled=True, daily_calls=AI_DAILY_CALLS))
    ap.save(cfg.tenant_id, {
        "industry": "other",
        "about": "Northfield Rentals hires out construction machines and equipment in and around Berlin: "
                 "excavators, lifts, compactors, concrete tools, power and climate units, from two yards "
                 "(North yard and South yard). Customers book a machine for a number of days, collect it or "
                 "have it delivered, and pay after it comes back. The workshop services the fleet and repairs "
                 "damage found at the return.",
        "glossary": [{"term": t, "meaning": m} for t, m in (
            ("hire", "a booking of one machine for a period (table Bookings)"),
            ("hand-over protocol", "the record of a machine leaving and coming back (table Handovers)"),
            ("take back", "filling in the return half of a hand-over protocol"),
            ("low-loader", "the truck that moves heavy machines (table Vehicles)"),
            ("excavator, digger", "a machine of the category Earthmoving"),
            ("lift, cherry picker, platform", "a machine of the category Access"),
            ("free, available", "not booked in the asked period and not In service"),
            ("overdue", "a machine not back after its To date, or an invoice unpaid after Payment due"))],
        "data_hints": "Equipment.Booked until = the end of the running or last reserved booking; empty means free "
                      "now.\nEquipment.Next booking from = the start of the next reservation; empty means none.\n"
                      "Free next week: the field Free next week is yes.\n"
                      "Free in another period: State is not In service, Booked until is empty or before the period "
                      "starts, Next booking from is empty or after the period ends."})
    print(f"  -> AI on ({AI_DAILY_CALLS} calls a day), company profile")


def next_numbers(T):
    """The next row is numbered right after the last one. Baserow draws from the No.
    counter for every row again each time the column is made or recomputed, so after a
    seed it stands at three times the row count (HO-2026-6015 right after HO-2026-1964)."""
    from backend.pg import pg_connect
    conn = pg_connect()
    try:
        cur = conn.cursor()
        for name in ("Handovers", "Invoices", "Service orders", "Enquiries"):
            fid = next(int(f["id"]) for f in table_fields(T[name]) if f["name"] == "No.")
            cur.execute(f"SELECT setval('field_{fid}_seq', (SELECT coalesce(max(field_{fid}), 1) "
                        f"FROM database_table_{int(T[name])} WHERE NOT trashed))")     # rows in the bin do not count
        conn.commit()
    finally:
        conn.close()


def morning(T, keep=4):
    """The story hands over every machine on its first day, so nothing would be left to
    press "Hand over" on. The day opens instead with `keep` of today's bookings still
    reserved: their protocol goes, the machine stands in the yard. One hire always stays
    handed over, or on a quiet Sunday the Dashboard's list of today's hand-overs is empty."""
    from datetime import date

    from seed_demo_ux import all_rows

    def val(x):
        return (x or {}).get("value") if isinstance(x, dict) else x

    def patch(table, row, body):
        _br_j(f"/api/database/rows/table/{int(T[table])}/{row}/?user_field_names=true", "PATCH", body)

    today = [b for b in all_rows(T["Bookings"]) if b["From"] == date.today().isoformat() and b["Equipment"]]
    left = keep - sum(val(b["Status"]) == "Reserved" for b in today)
    out = sorted((b for b in today if val(b["Status"]) == "Out" and len(b["Handovers"]) == 1),
                 key=lambda b: (len(b["Deliveries"]), b["Number"]))
    out = out[:max(min(left, len(out) - 1), 0)]
    for b in out:
        _br_j(f"/api/database/rows/table/{int(T['Handovers'])}/{b['Handovers'][0]['id']}/", "DELETE")
        patch("Bookings", b["id"], {"Status": "Reserved"})
        patch("Equipment", b["Equipment"][0]["id"], {"State": "Available"})
    print(f"  -> {len(out)} of today's bookings wait for their hand-over")


def start(cfg, T, F):
    next_numbers(T)
    for name, build in AUTOMATIONS:
        if wanted(cfg, name):
            build(cfg, F)
    if wanted(cfg, WEBHOOK):
        webhook(cfg, T)
    if wanted(cfg, AI_PROFILE):
        ai_profile(cfg)
    else:                                  # also after a seed that had turned it on
        from backend import ai_settings
        ai_settings.save(cfg.tenant_id, dict(ai_settings.load(cfg.tenant_id), enabled=False))
        print("  -> public variant: no mail, no outgoing calls, AI off")


def repair_formulas(tid):
    """A formula that named a field made afresh under the same name (No. after renumber)
    is written again with its own text, or Baserow keeps it broken."""
    for fd in table_fields(tid):
        if fd["type"] == "formula" and fd.get("error"):
            _br_j(f"/api/database/fields/{fd['id']}/", "PATCH", {"type": "formula", "formula": fd["formula"]})
