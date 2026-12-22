#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Who would the widget gates of T2444 newly refuse on ONE tenant? READ-ONLY.

Two passes, each judging the same request twice with the SHIPPED gate functions:
"before" = the two rules T2444 added are switched off in this process (an id that
is found nowhere is allowed; a switch works on any table), "after" = as shipped.
Only before=allowed, after=refused is reported.

  log      the tenant's requests in the LIVE access log that named a widget, were
           answered 2xx, replayed for every role set somebody holds.
  configs  every PUBLISHED page widget, section and record-card widget, asked for
           every table it carries and every operation it does not switch off.

Prints counts, request kinds, widget types, page ids, widget ids, table ids and
role slots. Never a row, a name, a label, a filter or a field value; an id that
does not look like one prints as <odd>. The log does not say WHO asked, so a
request refused for EVERY role may simply be an owner's or a designer's.

Reads: page_configs, record_layouts, sidebar and permission files, which role
sets exist (never who holds them), the schema (read-only database session),
journalctl. Writes nothing.

Run where the data is (production), from the tree that holds the new gates:
  python3 backend/scripts/check_widget_gates_tenant.py --tenant sandbox
Any tenant but northwind and sandbox needs the maintainer's yes, quoted in --client-approved.
Exit: 0 nothing newly refused, 1 something is (or could not be judged), 2 usage.
"""
import argparse
import collections
import json
import os
import re
import subprocess
import sys
import urllib.parse

OWN = ("northwind", "sandbox")
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ADD = [("allowAddRow", "allowAdd"), ("allowCreateRecord", "allowAdd")]
OPS = {"add": ADD, "form": ADD, "delete": [("allowDelete", None)], "copy": [("allowCopy", None)],
       "bulk-edit": [("allowBulkEdit", None)], "move": [("manualOrderEnabled", None)],
       "link": [("allowLink", None)], "unlink": [("allowUnlink", None)]}
_T = r"^/api/baserow/tables/(\d+)"
# Settings that name a table the panel only READS (marked days) or whose writes go
# to the widget's own table (a link column). Refusing a write there is the point.
READ_ONLY = ("specialDays", "linkRowTableId")
ROUTES = [("POST", _T + r"/rows$", "add"), ("DELETE", _T + r"/rows/\d+$", "delete"),
          ("POST", _T + r"/rows/bulk-delete$", "delete"), ("POST", _T + r"/rows/\d+/duplicate$", "copy"),
          ("POST", _T + r"/rows/bulk-duplicate$", "copy"), ("POST", _T + r"/rows/bulk-patch$", "bulk-edit"),
          ("PATCH", _T + r"/rows/\d+/move$", "move"), ("POST", r"^/api/record-forms/(\d+)/submit$", "form"),
          ("DELETE", _T + r"/links/[^/]+/\d+$", "unlink"), ("POST", _T + r"/links/[^/]+/\d+(?:/batch)?$", "link")]
LINE = re.compile(r'"(GET|POST|PATCH|PUT|DELETE) (/api/\S+) HTTP/[\d.]+" (\d{3})')


def safe(v):
    v = str(v)
    return v if re.match(r"^[\w.\-]{1,64}$", v) else "<odd>"


def setup(data_dir):
    os.environ["PANEL_DATA_DIR"] = data_dir      # the beta tree would read its own, empty folder
    sys.path.insert(0, ROOT)
    os.chdir(ROOT)
    with open(os.path.join(ROOT, ".env"), encoding="utf-8") as f:
        for ln in f:
            ln = ln.strip()
            if ln and ln[0] != "#" and "=" in ln:
                k, v = ln.split("=", 1)
                os.environ.setdefault(k, v.strip().strip('"').strip("'"))
    os.environ["PGOPTIONS"] = "-c default_transaction_read_only=on"
    import logging
    logging.disable(logging.CRITICAL)
    from backend.pg import pg_connect
    conn = pg_connect()
    try:
        cur = conn.cursor()
        cur.execute("SHOW transaction_read_only")
        if cur.fetchone()[0] != "on":
            sys.exit("refusing to run: the database session is not read-only")
    finally:
        conn.close()


class Gates:
    """The shipped gates, with T2444's two additions on or off."""

    def __init__(self, tenant):
        from backend import baserow_rows_common as B
        from backend import permissions as P
        from backend import table_reach as R
        from backend import widget_context as W
        self.B, self.P, self.R, self.W, self.tenant = B, P, R, W, tenant
        self.locate, self.bound = W.locate, B._require_bound
        # One run = one state of the files: remember what the gates would recompute
        # per request (the reach of a role, a parsed page, the id index).
        self._memo(R, "reachable_tables", lambda cur: "+".join(cur["user"]["roles"]))
        self._memo(P, "_load_page_config", lambda *a: a)
        self._memo(W, "_index", lambda *a: a)

    @staticmethod
    def _memo(mod, name, key):
        real, seen = getattr(mod, name), {}

        def cached(*a):
            k = key(*a)
            if k not in seen:
                seen[k] = real(*a)
            return seen[k]
        setattr(mod, name, cached)

    def who(self, role):
        return {"tenant_id": self.tenant, "session": {"login": "gate-check"},
                "user": {"roles": role.split("+"), "name": "gate-check"}}

    def reaches(self, cur, tid):
        reach = self.R.reachable_tables(cur)
        return reach is None or int(tid) in reach

    def _ask(self, cur, page, wid, tid, op, host):
        from fastapi import HTTPException
        try:
            if not self.P.is_widget_accessible(cur, page, wid):
                return "hidden from the role" if self.hidden(cur, page, wid) else "no such widget for the role"
            self.P.hidden_cols_for_request(cur, page, wid)
            if op:
                self.B._require_widget_op(cur, page, wid, OPS[op], recordTableId=host, table_id=tid)
            return None
        except HTTPException as exc:
            return str(exc.detail) if exc.status_code == 403 else "http %d" % exc.status_code

    def via_link(self, cur, page, wid, tid):
        """"+ new" in a linked cell posts the form with the cell's widget and names
        the LINK FIELD in the body, which no access log shows: may this role add
        through a link field of the widget's own table? (add_linked_gate)"""
        from backend.add_linked_gate import add_linked_allowed
        from backend.permissions_common import _field_meta_fields
        w = self.P._find_widget(self.P._load_page_config(page, self.tenant) or {}, wid)
        host = self.P._widget_table_id(w)
        for col, e in (_field_meta_fields(int(host), self.tenant) if host else {}).items():
            if isinstance(e, dict) and e.get("allowAddLinked") is True and add_linked_allowed(
                    cur, int(tid), self.tenant, {"tableId": host, "fieldId": col}, e.get("addLinkedFormId")):
                return True
        return False

    def hidden(self, cur, page, wid):
        """The id is real: the designer (or the sidebar) keeps it from this role."""
        return bool(self.W._index(self.tenant, "live").get(str(wid)))

    def newly(self, cur, page, wid, tid, op=None, host=None):
        """Why the request is refused now, None when it is not or was before."""
        if op == "form" and self.via_link(cur, page, wid, tid):
            return None
        after = self._ask(cur, page, wid, tid, op, host)
        if after is None:
            return None
        self.W.locate = lambda *_a: [("page", None)]
        self.B._require_bound = lambda *_a, **_k: None
        try:
            before = self._ask(cur, page, wid, tid, op, host)
        finally:
            self.W.locate, self.B._require_bound = self.locate, self.bound
        return after if before is None else None


def configs(tenant):
    """(pages, cards) as published: {page id: cfg}, {table id: cfg}."""
    from backend import tenant_paths as tp
    from backend.pageconfig_schema import normalize_page_config
    from backend.recordlayout_schema import normalize_record_layouts
    out, bad, ns = ({}, {}), 0, tp.NS_LIVE
    for i, d in enumerate((tp.page_configs_dir(tenant, ns), tp.record_layouts_dir(tenant, ns))):
        for name in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            stem = name[:-5]
            if not name.endswith(".json") or (i and not stem.isdigit()):
                continue
            try:
                with open(os.path.join(d, name), encoding="utf-8") as f:
                    raw = json.load(f)
                out[i][stem] = normalize_record_layouts(raw, int(stem)) if i else normalize_page_config(raw)
            except (OSError, ValueError, TypeError, AttributeError):
                bad += 1
    return out[0], out[1], bad


def role_sets(tenant):
    """The role sets active people without the owner role hold, as "role2+role5",
    and how many accounts were read. Only the sets and the count leave this function."""
    from backend.permissions_common import coerce_roles
    from backend.tenant_users import list_tenant_users
    sets, users = set(), list_tenant_users(tenant)      # [] also when the read failed: the count says so
    for u in users:
        got = coerce_roles(u.get("roles") or [u.get("role")])
        if u.get("active") is not False and got and "owner" not in got:
            sets.add("+".join(sorted(got, key=lambda x: (len(x), x))))
    return sorted(sets, key=lambda x: (len(x), x)), len(users)


def slots_named(pages, cards):
    """role1, every slot a page or card rule names, and one nobody names."""
    got = set(re.findall(r'"(role\d{1,2})"', json.dumps([pages, cards]))) | {"role1", "role20"}
    return sorted(got, key=lambda x: (len(x), x))


def tables_and_ops(w):
    """{table id: the setting that names it} for every *tableId key the widget
    carries outside its buttons, and the operations it does not switch off."""
    tabs, flags = {}, {}

    def walk(node, where):
        if isinstance(node, list):
            for v in node:
                walk(v, where)
        if not isinstance(node, dict):
            return
        for k, v in node.items():
            if k.lower().endswith("tableid") and str(v or "").isdigit():
                tabs.setdefault(int(v), where if k == "tableId" else k)
            elif isinstance(v, bool):
                flags.setdefault(k, []).append(v)
            elif k not in ("buttons", "recordButtons"):
                walk(v, k)
    walk({k: v for k, v in w.items() if k != "shared"} if isinstance(w.get("shared"), dict) else w, "config")
    own = (w.get("shared") or {}).get("tableId") if isinstance(w.get("shared"), dict) else None
    if str(own or "").isdigit():
        tabs[int(own)] = "shared"
    data = str(w.get("type")) in ("data", "linked", "master_detail")
    ops = [op for op, pairs in OPS.items() if op != "form"
           if any(any(flags.get(k, [])) or (data and k not in flags) for p in pairs for k in p if k)]
    return tabs, ops


def button_tables(w):
    from backend.widget_context import widget_buttons
    out = set()
    for b in widget_buttons(w):
        a = b.get("action") if isinstance(b.get("action"), dict) else {}
        if a.get("kind") == "form" and str(a.get("tableId") or "").isdigit():
            out.add((int(a["tableId"]), json.dumps(b, sort_keys=True)))
    return out


def log_shapes(tenant, unit, days):
    """Counter of (kind, table, page, widget, host) for the tenant's 2xx requests."""
    from backend.tenant_context import filter_table_ids_in_tenant
    raw, seen = collections.Counter(), 0
    p = subprocess.Popen(["journalctl", "-u", unit, "--no-pager", "-o", "cat", "--since",
                          "%d days ago" % days, "-g", "widgetId="], stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, text=True, errors="replace")
    for ln in p.stdout:
        m = LINE.search(ln)
        if not m or m.group(3)[0] != "2":
            continue
        path, _, qs = m.group(2).partition("?")
        q = {k: v[0] for k, v in urllib.parse.parse_qs(qs).items()}
        op, tid = None, None
        for verb, rx, name in ROUTES:
            hit = re.match(rx, path) if verb == m.group(1) else None
            if hit:
                op, tid = name, hit.group(1)
                break
        if tid is None:
            hit = re.search(r"/(?:tables|record-forms)/(\d+)", path)
            tid = hit.group(1) if hit else q.get("tableId")
        if not str(tid or "").isdigit() or not q.get("widgetId"):
            continue
        seen += 1
        raw[(op, str(tid), q.get("pageId"), q["widgetId"], q.get("recordTableId"))] += 1
    p.wait()
    mine = set(filter_table_ids_in_tenant(sorted({k[1] for k in raw}), tenant))
    if seen and not mine:
        print("  note: no request in the log is on a table of this tenant")
    return collections.Counter({k: n for k, n in raw.items() if k[1] in mine})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tenant", required=True)
    ap.add_argument("--days", type=int, default=10)
    ap.add_argument("--unit", default="edablo")
    ap.add_argument("--data-dir", default="/srv/edablo-data", help="the LIVE tenants' config folder")
    ap.add_argument("--roles", default="", help="judge these role sets instead, e.g. role1,role2+role5")
    ap.add_argument("--client-approved", default="", help="the maintainer's yes for this tenant, quoted with its date")
    a = ap.parse_args()
    if a.tenant not in OWN and not a.client_approved.strip():
        print("refusing: %s is a client tenant; it needs the maintainer's explicit yes (--client-approved)" % safe(a.tenant))
        return 2
    setup(a.data_dir)
    g = Gates(a.tenant)
    pages, cards, bad = configs(a.tenant)
    if not pages:
        print("no published pages for tenant %s" % safe(a.tenant))
        return 2
    roles, users = role_sets(a.tenant)
    real = bool(roles) and not a.roles
    # Nobody below owner yet: ask for every slot the published rules tell apart.
    roles = [r for r in a.roles.split(",") if r] or roles or slots_named(pages, cards)
    who = {r: g.who(r) for r in roles}
    print("tenant %s  pages %d  record cards %d  unreadable files %d  roles %s"
          % (safe(a.tenant), len(pages), len(cards), bad, ",".join(roles) + ("  (held by people; %d accounts read)" % users if real else "  (stand-ins; %d accounts read, none below owner or --roles given)" % users)), flush=True)
    total = report_log(g, who, a)
    total += report_configs(g, who, pages, cards)
    print("RESULT: %d newly refused" % total if total else "RESULT: nothing newly refused")
    return 1 if total or bad else 0


def names(hit, who):
    return "all" if len(hit) == len(who) else ",".join(sorted(hit, key=lambda r: (len(r), r)))


def show(title, rows):
    print("  %s: %d" % (title, len(rows)))
    for r in sorted(rows, key=str):
        print("    " + "  ".join(r))


def report_log(g, who, a):
    shapes = log_shapes(a.tenant, a.unit, a.days)
    some, every, hid, unreach = [], [], collections.Counter(), 0
    for (op, tid, page, wid, host), n in shapes.items():
        able = [r for r, c in who.items() if op in ("add", "form") or g.reaches(c, tid)]   # a form may add where the role reads nothing
        unreach += 0 if able else n
        why = {r: g.newly(who[r], page, wid, tid, op, host) for r in able}
        hit = [r for r in able if why[r]]
        if hit and all(why[r].startswith("hidden") for r in hit):
            hid["card" if host else "page"] += n
            if len(hit) < len(able):
                continue      # somebody who may see it exists, and the panel hides it from the others
        if hit:
            row = ("x%d" % n, op or "read", "table=" + tid, "page=" + safe(page), "widget=" + safe(wid),
                   "card=" + safe(host or "-"), "roles=" + names(hit, who), "why=" + why[hit[0]])
            (every if len(hit) == len(able) else some).append(row)
    print("LOG  %s, %d days: %d requests with a widget, %d shapes" % (a.unit, a.days, sum(shapes.values()), len(shapes)))
    print("  on tables no role reaches (owner or designer traffic): %d requests" % unreach)
    print("  a real widget the designer hides from some roles, asked for by id: %d requests" % sum(hid.values()))
    show("refused for every role that reaches the table", every)
    show("refused for some roles", some)
    return len(every) + len(some)


def report_configs(g, who, pages, cards):
    from backend.card_scope import layout_widgets
    from backend.pageconfig_schema import iter_widgets
    asked, rows, types = 0, {}, collections.Counter()

    def ask(cur, role, page, wid, w, host=None):
        nonlocal asked
        tabs, ops = tables_and_ops(w)
        jobs = [(None, t) for t in tabs or {0}] + [(op, t) for op in ops for t in tabs]
        if host is not None:      # the linked list of a card edits the link on the host table
            jobs += [(op, int(host)) for op in ("link", "unlink") if op in ops]
        from backend.permissions import button_pressable
        jobs += [("add", t) for t, b in button_tables(w) if button_pressable(json.loads(b), cur)]
        for op, t in jobs:
            asked += 1
            why = g.newly(cur, page, wid, t, op, host)
            if why:
                key = ("type=" + safe(w.get("type")), "widget=" + safe(wid), "card=" + safe(host) if host else "page=" + safe(page),
                       "table=%s" % (t or "-"), "setting=" + safe(tabs.get(t, "button")), "why=" + why)
                hit = rows.setdefault(key, (set(), set()))
                hit[0].add(role)
                hit[1].add(op or "read")

    for role, cur in who.items():
        openp = [p for p in pages if not g.R.nav_page_blocked(cur, p)]
        for p in openp:
            for w in iter_widgets(pages[p]):
                wid = w.get("id") or w.get("widgetId") or w.get("i")
                if wid and g.P._page_widget_verdict(set(role.split("+")), pages[p], wid):
                    types[safe(w.get("type"))] += 1
                    ask(cur, role, p, wid, w)
        for host, cfg in cards.items():
            if not openp or not g.reaches(cur, host):
                continue
            for _lay, _sec, wid, w in layout_widgets(cfg):
                if g.W.record_widget_open(cur, int(host), str(wid), w):
                    types["card:" + safe(w.get("type"))] += 1
                    ask(cur, role, openp[0], str(wid), w, host)
    print("CONFIGS  %d questions; widgets shown, by type (once per role): %s"
          % (asked, ", ".join("%s=%d" % kv for kv in sorted(types.items()))))
    read, write = [], []
    for k, (roles, ops) in rows.items():
        row = k + ("ops=" + ",".join(sorted(ops)), "roles=" + names(roles, who))
        (read if "read" in ops or "setting=shared" in k or "setting=button" in k else write).append(row)
    show("a published widget that would be refused", read)
    known = [x for x in write if x[4][8:] in READ_ONLY]
    print("  switch no longer works on a table the widget only reads (intended): %d widgets" % len(known))
    write = [x for x in write if x not in known]
    show("a write to a second table the widget names", write)
    return len(read) + len(write)


if __name__ == "__main__":
    sys.exit(main())
