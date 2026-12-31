# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2562: who sees a table, a page or a widget -- and WHY a role does not.

The owner asks their assistant "why does the office not see this list?". The answer
is never computed here: the gates that decide it on every request are asked (table_reach,
widget_scope, table_access, field roles, the row rules), and this module only puts the
reason into a sentence. A verdict without a known reason says so instead of guessing.

What a role sees NOW is judged on the LIVE pages. A page of the draft that is not
published, or is published differently, is named as such: table access works at once,
pages work after Publish.

Owner only (router_ai_builder). Roles come with the number of people in them: no
name, no e-mail and no record leaves this module. Each role is judged on its own; a
person with two roles sees what either of them sees."""
import os

from . import table_reach as tr
from . import table_sight as ts
from . import widget_scope as ws
from .permissions_common import _iter_widgets_any, _widget_perms, can_access_widget
from .table_access import load as access_rules
from .tenant_paths import NS_DRAFT, NS_LIVE, page_configs_dir, sidebar_config_dir
from .widget_tables import widget_tables

MULTI_ROLE = ("Each role is judged on its own. A person with two roles sees what either of them sees. "
              "The owner and people with the Designer right see everything.")


class NotFound(LookupError):
    """The table, page, widget or role is not in this workspace."""


def _as_role(tenant, role):
    return {"tenant_id": tenant, "user": {"roles": [role]}, "session": {}}


def _page_cfg(tenant, page_id, ns):
    """The page file as the gates read it (raw), or None. The id is looked up, never joined blindly."""
    if not page_id or not all(c.isalnum() or c in "-_" for c in str(page_id)):
        return None
    cfg = tr._load(os.path.join(page_configs_dir(tenant, ns), "%s.json" % page_id))
    return cfg if isinstance(cfg, dict) else None


class _Report:
    def __init__(self, tenant):
        from .interface_versions import _page_label_map_from_sdir
        self.tenant = tenant
        self.slots, self.labels = ts._slots(tenant)
        self.rules = access_rules(tenant)
        self.full = {ns: tr.sidebar_config(tenant, ns) for ns in (NS_LIVE, NS_DRAFT)}
        names = {}
        for ns in (NS_LIVE, NS_DRAFT):
            names.update(_page_label_map_from_sdir(sidebar_config_dir(tenant, ns)))
        self.page_names = names
        self.tables = _tenant_table_names(tenant)
        self._shown = {}

    # ── words ───────────────────────────────────────────────────────────────
    def role_names(self, roles):
        return ", ".join('"%s"' % self.labels.get(r, r) for r in roles)

    def page_name(self, pid):
        return self.page_names.get(pid) or pid

    def table_name(self, tid):
        return self.tables.get(tid) or "table %s" % tid

    def only_for(self, what, gate):
        """The sentence for a visibleTo / ownerOnly pair that shut a role out."""
        if gate.get("ownerOnly"):
            return "%s is for the owner only" % what
        return "%s is only for %s" % (what, self.role_names(gate.get("visibleTo") or []))

    # ── table ───────────────────────────────────────────────────────────────
    def table_shut(self, tid, role):
        """Why the table setting shuts the role out, or None."""
        allow = self.rules.get(tid)
        if not allow or role in allow:
            return None
        if allow == ["owner"]:
            return "the table is open to the owner only"
        return "the table is open only to %s" % self.role_names(allow)

    def shown_on(self, role, ns):
        """{table id: [page id]} -- the pages whose widgets show it to this role."""
        key = (role, ns)
        if key not in self._shown:
            out = {}
            for pid in ws._menu_page_ids(self.tenant, {role}, ns):
                for w in ws._role_widgets(_page_cfg(self.tenant, pid, ns) or {}, {role}):
                    for t in widget_tables(w):
                        if pid not in out.setdefault(t, []):
                            out[t].append(pid)
            self._shown[key] = out
        return self._shown[key]

    def table_for(self, tid, role, reach):
        """{sees, reason, pages?, ...} for one table and one role."""
        pages = self.shown_on(role, NS_LIVE).get(tid, [])
        shut = self.table_shut(tid, role)
        if shut:
            out = {"sees": False, "reason": shut}
            if pages:
                out["emptyOn"] = [self.page_name(p) for p in pages]
            return out
        if tid not in reach:
            draft = self.shown_on(role, NS_DRAFT).get(tid, [])
            if draft:
                return {"sees": False, "reason": "the table is open to this role, but the page that shows it "
                                                 "is not published yet",
                        "afterPublish": [self.page_name(p) for p in draft]}
            return {"sees": False, "reason": "the table is on no page, record card or link this role can open"}
        out = {"sees": True, "pages": [self.page_name(p) for p in pages]}
        if not pages:
            out["reason"] = "through a record card, a button or a linked record; no page of this role lists it"
        return out

    def limits(self, cur, tid, role):
        """What narrows a table the role DOES see: hidden fields and rows."""
        from .permissions_fields import field_role_blocked_cols
        from .row_scope_store import rules_for_table
        from .schema_lookup import field_catalog
        out = {}
        blocked = field_role_blocked_cols(tid, {role}, self.tenant)
        hidden = [n for f, n, _m in field_catalog(cur, tid, every=True) if "field_%s" % f in blocked]
        if hidden:
            out["hiddenFields"] = hidden
        rows = []
        if rules_for_table(self.tenant, tid).get(role):
            rows.append("only the records that match this role's row rule")
        who = _as_role(self.tenant, role)
        mode, entries = ws.panel_boundary(who, tid)
        if mode == "trees":
            rows.append("only the records shown by the lists on: %s" % ", ".join(
                dict.fromkeys(self.page_name(p) for p, _w, _t in entries)))
        elif mode == "cards":
            rows.append("only the records shown on record cards this role can open")
        elif mode == "none":
            rows.append("no records: no list and no record card of this role shows the table")
        if rows:
            out["rows"] = rows
        return out

    # ── page ────────────────────────────────────────────────────────────────
    def page_for(self, pid, role, ns):
        """(opens, reason) for one page and one role in one namespace."""
        full = self.full[ns]
        if pid not in set(tr.menu_page_ids(full)):
            return False, "the page is not in the menu"
        if _page_cfg(self.tenant, pid, ns) is None:
            return False, "the page has no saved content"
        if pid not in tr.blocked_pages({role}, full):
            return True, None
        why = []
        for sec in full.get("sections") or []:
            for sub in (sec.get("subs") or []) if isinstance(sec, dict) else []:
                if not isinstance(sub, dict) or tr._page_id_of(sub) != pid:
                    continue
                for what, gate in (('the menu section "%s"' % (sec.get("label") or ""), sec), ("the page", sub)):
                    if not can_access_widget({role}, {"visibleTo": gate.get("visibleTo"),
                                                      "ownerOnly": bool(gate.get("ownerOnly"))}):
                        why.append(self.only_for(what, gate))
        return False, "; ".join(dict.fromkeys(why)) or "the menu does not open the page to this role"

    def page_now(self, pid, role):
        """The live answer, with what Publish would change."""
        in_live = pid in set(tr.menu_page_ids(self.full[NS_LIVE])) and _page_cfg(self.tenant, pid, NS_LIVE) is not None
        sees, why = self.page_for(pid, role, NS_LIVE)
        after, after_why = self.page_for(pid, role, NS_DRAFT)
        out = {"sees": sees}
        if why:
            out["reason"] = why if in_live else "the page is not published yet"
        if after != sees:
            out["afterPublish"] = {"sees": after, **({"reason": after_why} if after_why else {})}
        elif not in_live and after_why:
            out["reason"] += "; " + after_why
        return out

    # ── widget ──────────────────────────────────────────────────────────────
    def widget_why(self, cfg, wid, role):
        """Which gate on the way to the widget shuts the role out (the verdict is _role_widgets')."""
        for view in cfg.get("views") or []:
            if not isinstance(view, dict):
                continue
            vt = view.get("visibleTo") if isinstance(view.get("visibleTo"), list) else view.get("roles")
            tab = {"visibleTo": vt if isinstance(vt, list) else None, "ownerOnly": bool(view.get("ownerOnly"))}
            secs = view.get("sections") if isinstance(view.get("sections"), list) else [None]
            for sec in secs:
                probe = {"sections": [sec]} if isinstance(sec, dict) else view if sec is None else {}
                for w in _iter_widgets_any({"_v": cfg.get("_v"), "views": [probe]}):
                    if not isinstance(w, dict) or _wid(w) != wid:
                        continue
                    header = (sec or {}).get("header") or {}
                    for what, gate in (('the page tab "%s"' % (view.get("name") or view.get("label") or ""), tab),
                                       ('the section "%s"' % (header.get("title") or header.get("label") or ""), header),
                                       ("the widget", _widget_perms(w))):
                        if not can_access_widget({role}, gate):
                            return self.only_for(what, gate)
        return None

    def widget_for(self, pid, wid, role, ns):
        opens, why = self.page_for(pid, role, ns)
        cfg = _page_cfg(self.tenant, pid, ns) or {}
        w = _find(cfg, wid)
        if w is None:
            return {"sees": False, "reason": "the widget is not on the published page"}
        if not opens:
            return {"sees": False, "reason": why}
        if not any(_wid(x) == wid for x in ws._role_widgets(cfg, {role})):
            return {"sees": False, "reason": self.widget_why(cfg, wid, role)
                    or "the page hides the widget from this role"}
        shut = {t: self.table_shut(t, role) for t in sorted(widget_tables(w))}
        shut = {t: r for t, r in shut.items() if r}
        if not shut:
            return {"sees": True}
        text = "; ".join('%s ("%s")' % (r, self.table_name(t)) for t, r in shut.items())
        if len(shut) == len(widget_tables(w)):
            return {"sees": False, "reason": 'the widget says "You have no access to this table": ' + text}
        return {"sees": True, "reason": "without a part of its data: " + text}


def _wid(w):
    return str(w.get("id") or w.get("widgetId") or w.get("i") or "")


def _find(cfg, wid):
    return next((w for w in _iter_widgets_any(cfg or {}) if isinstance(w, dict) and _wid(w) == wid), None)


def _tenant_table_names(tenant):
    """{id: name} of the data tables of the workspace (the owner's table list)."""
    from .pg import pg_connect
    from .widget_scope_preview import _names, _tenant_tables
    conn = pg_connect()
    try:
        cur = conn.cursor()
        return {int(t): n for t, n in _names(cur, _tenant_tables(cur, tenant)).items()}
    finally:
        conn.close()


def _people(tenant):
    """{role: number of active people}, or None when the list of people is unavailable."""
    from .tenant_users import list_tenant_users
    users = [u for u in list_tenant_users(tenant) if u.get("active")]
    if not users:          # it answers [] on a failure too, and a workspace always has an owner
        return None
    out = {}
    for u in users:
        for r in set(u.get("roles") or []):
            out[r] = out.get(r, 0) + 1
    return out


def _roles(rep, people):
    return [{"id": r, "name": rep.labels.get(r, r), "people": None if people is None else people.get(r, 0)}
            for r in ["owner", *rep.slots]]


def _mismatches(rep, page=None, table=None, role=None):
    """Pages that show a role a table closed to it: the T2561 warning, over every draft page."""
    out = []
    for p in ts.closed_in_draft(rep.tenant, rep.page_name, changed_only=False):
        for t in p["tables"]:
            missing = [r for r in t["missing"] if role in (None, r)]
            if t["id"] not in rep.tables or not missing or page not in (None, p["id"]) or table not in (None, t["id"]):
                continue
            out.append({"page": p["id"], "pageName": p["label"], "tableId": t["id"], "table": rep.table_name(t["id"]),
                        "rolesWithoutAccess": [rep.labels.get(r, r) for r in missing]})
    return out


def report(tenant, table=None, page=None, widget=None, role=None):
    """The answer of GET /api/ai-builder/access. One of table / page (+ widget) / role, or
    none of them for the overview. `role` next to a table or a page narrows the answer to it."""
    rep = _Report(tenant)
    if role:
        role = next((r for r in rep.slots if role.strip().lower() in (r, str(rep.labels.get(r, "")).strip().lower())), None)
        if not role:
            raise NotFound("No such active role in this workspace. Call without arguments for the list "
                           "(the owner sees everything and is not judged).")
    judged = [role] if role else rep.slots
    out = {"roles": _roles(rep, _people(tenant)), "note": MULTI_ROLE}

    def per_role(judge):
        return [{"role": r, "name": rep.labels.get(r, r), **judge(r)} for r in judged]

    if table is not None:
        if table not in rep.tables:
            raise NotFound("No such table in this workspace.")
        from .pg import pg_connect
        verdicts = {r: rep.table_for(table, r, tr.reachable_tables(_as_role(tenant, r)) or set()) for r in judged}
        conn = pg_connect()
        try:
            cur = conn.cursor()
            for r, v in verdicts.items():
                if v["sees"]:
                    v.update(rep.limits(cur, table, r))
        finally:
            conn.close()
        allow = rep.rules.get(table)
        out["table"] = {"id": table, "name": rep.table_name(table),
                        "openTo": "everyone" if not allow else [rep.labels.get(r, r) for r in allow]}
        out["access"] = per_role(verdicts.get)
        out["mismatches"] = _mismatches(rep, table=table, role=role)
        return out
    if page:
        cfgs = {ns: _page_cfg(tenant, page, ns) for ns in (NS_LIVE, NS_DRAFT)}
        if not any(cfgs.values()):
            raise NotFound("No such page in this workspace.")
        out["page"] = {"id": page, "name": rep.page_name(page), "published": cfgs[NS_LIVE] is not None}
        if widget:
            from .occurrences import _widget_label
            w = _find(cfgs[NS_DRAFT], widget) or _find(cfgs[NS_LIVE], widget)
            if w is None:
                raise NotFound("No such widget on this page.")
            out["widget"] = {"id": widget, "type": w.get("type"), "name": _widget_label(w),
                             "tables": [{"id": t, "name": rep.table_name(t)} for t in sorted(widget_tables(w))]}

            def judge(r):
                live = rep.widget_for(page, widget, r, NS_LIVE)
                draft = rep.widget_for(page, widget, r, NS_DRAFT)
                return live if draft["sees"] == live["sees"] else dict(live, afterPublish=draft)
            out["access"] = per_role(judge)
        else:
            out["access"] = per_role(lambda r: rep.page_now(page, r))
        out["mismatches"] = _mismatches(rep, page=page, role=role)
        return out
    if role:
        reach = tr.reachable_tables(_as_role(tenant, role)) or set()
        pages = list(dict.fromkeys(tr.menu_page_ids(rep.full[NS_LIVE]) + tr.menu_page_ids(rep.full[NS_DRAFT])))
        out["role"] = role
        out["pages"] = [{"id": p, "name": rep.page_name(p), **rep.page_now(p, role)} for p in pages]
        out["tables"] = [{"id": t, "name": n, **rep.table_for(t, role, reach)}
                         for t, n in sorted(rep.tables.items(), key=lambda x: (str(x[1]).lower(), x[0]))]
        out["mismatches"] = _mismatches(rep, role=role)
        return out
    out["limitedTables"] = [{"id": t, "name": rep.table_name(t), "openTo": [rep.labels.get(r, r) for r in allow]}
                            for t, allow in sorted(rep.rules.items()) if t in rep.tables]
    out["mismatches"] = _mismatches(rep)
    return out
