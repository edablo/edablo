# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2436 stage 3 -- everything copy_import does to Baserow, the panel's tables and the
company's settings. One class, so the engine is tested with a fake in its place."""
from __future__ import annotations

import json
import os
import time

from fastapi import HTTPException

from . import app_template_apply as att
from . import table_access
from .app_template_ops import BaserowOps, _br_j
from .atomic_json import write_json_atomic
from .copy_package import CopyError
from .pg import pg_connect
from .platform_tables import hidden_table_ids
from .rawdata_common import invalidate_schema_cache
from .tenant_manager import tenant_app_ids

_LOOK = ("font", "radius", "hideLogo", "accentColor", "globalColor", "sidebarTone")


# a stored comment: 20,000 typed characters (router_comments) plus what cleaning adds
_COMMENT_MAX = 40000

class Refused(Exception):
    """Baserow does not accept this value or setting; nothing was written."""


def sentence(detail):
    """The reason in an answer, as a person can read it: the owner sees it in the report
    of the upload (T2636). Baserow's own may be a list written as text: '["The field ..."]'."""
    if isinstance(detail, str) and detail.lstrip()[:1] in ("[", "{"):
        try:
            detail = json.loads(detail)
        except ValueError:
            pass            # an ordinary text that begins with a bracket
    if isinstance(detail, dict):
        params = detail.get("params") if isinstance(detail.get("params"), dict) else {}
        inner = params.get("message") or detail.get("message") or detail.get("detail") or detail.get("error")
        if inner:
            return sentence(inner)
        if detail.get("code"):
            return "the setting was not accepted (%s)" % str(detail["code"]).replace("_", " ")[:100]
        detail = [v for k, v in detail.items() if k != "code"]
    if isinstance(detail, (list, tuple)):
        parts = [sentence(x) for x in detail[:5]]
        detail = " ".join(dict.fromkeys(p for p in parts if p))
    return " ".join(str(detail or "").split())[:300] or "the setting was not accepted"


def _strict(path, method, body, timeout=150):
    try:
        return _br_j(path, method, body, raise_400_as_422=True, timeout=timeout)
    except HTTPException as e:
        if e.status_code == 422:
            raise Refused(sentence(e.detail)) from e
        raise


_LATER = (423, 429)             # writing is paused for a moment, or too many requests: not a "no"


def _later(e):
    return e.status_code in _LATER or (e.status_code == 502 and str(e.detail).startswith("Baserow 429"))


def _patiently(call, server_errors=True):
    """call(), again after 3, 10 and 30 s when the answer is "later" (T2636), and once after
    3 s when it is a server error. An answer that stays the same is raised: then the upload
    fails whole and is taken back."""
    for wait in (3, 10, 30, None):
        try:
            return call()
        except HTTPException as e:
            later = _later(e)          # _br_j reports a 429 of Baserow as 502 "Baserow 429"
            if wait is None or not (later or (server_errors and e.status_code >= 500 and wait == 3)):
                raise
            time.sleep(wait)


def _br_patient(*a, **k):
    return _patiently(lambda: _br_j(*a, **k), server_errors=False)


class ImportOps:
    BATCH = 200
    Refused = Refused

    def __init__(self, tenant_id, login):
        self.tenant, self.login, self.base = tenant_id, login, BaserowOps()
        self.app = int(tenant_app_ids(tenant_id)[0])

    # tables -----------------------------------------------------------------
    def table_names(self):
        return self.base.table_names(self.tenant)

    def max_table_id(self):
        return self.base.max_table_id(self.app)

    def list_tables(self):
        return self.base.list_tables(self.app)

    def create_table(self, name, primary):
        return self.base.create_table(self.app, name, primary)

    def restrict_table(self, tid):
        self.base.restrict_table(self.tenant, tid, self.login)

    def delete_table(self, tid):
        self.base.delete_table(tid)
        self.base.forget_table_access(self.tenant, tid, self.login)
        self._forget_row_rules(tid)

    def create_field(self, tid, body):
        made = _strict(f"/api/database/fields/table/{int(tid)}/", "POST", body)
        invalidate_schema_cache(int(tid))
        return made

    def update_field(self, tid, fid, body):
        made = _strict(f"/api/database/fields/{int(fid)}/", "PATCH", body)
        invalidate_schema_cache(int(tid))
        return made

    # rows -------------------------------------------------------------------
    def create_rows(self, tid, items):
        r = _strict(f"/api/database/rows/table/{int(tid)}/batch/?send_webhook_events=false", "POST", {"items": items})
        return [int(i["id"]) for i in r["items"]]

    def update_rows(self, tid, items):
        _strict(f"/api/database/rows/table/{int(tid)}/batch/?send_webhook_events=false", "PATCH", {"items": items})

    def upload(self, name, f):
        from .file_tokens import register
        from .outbound_http import store_file
        r = store_file(name, f)
        if not r.ok:
            raise CopyError("An attachment was not accepted (%d): %s" % (r.status_code, name[:120]))
        register(self.tenant, [r.json()["name"]], "upload")
        return r.json()["name"]

    def people(self):
        """(user id, e-mail) of the members of the company's workspace."""
        return self._query("SELECT DISTINCT u.id, u.email FROM public.auth_user u "
                           "JOIN public.core_workspaceuser w ON w.user_id = u.id "
                           "JOIN public.core_application a ON a.workspace_id = w.workspace_id WHERE a.id = %s", self.app)

    def logins(self):
        from .tenant_users import list_tenant_users
        return [u["email"] for u in list_tenant_users(self.tenant) or [] if u.get("email")]

    def _query(self, q, *args):
        conn = pg_connect()
        try:
            with conn, conn.cursor() as cur:
                cur.execute(q, args)
                return cur.fetchall() if cur.description else cur.rowcount
        finally:
            conn.close()

    # pages and settings -----------------------------------------------------
    def new_page_id(self):
        return att.new_id()

    def add_sections(self, _root, sections, look):
        """-> the look settings taken over: only what this company has not set."""
        stored = att._read_json(att._sidebar_path(self.tenant), None)
        stored = stored if isinstance(stored, dict) else None
        doc = dict(stored or {})
        taken = [k for k in _LOOK if look.get(k) and not doc.get(k)]
        doc.update({k: look[k] for k in taken})
        doc["sections"] = list(doc.get("sections") or []) + sections
        att._write_sidebar(self.tenant, doc, stored)
        return taken

    def remove_sections(self, root, ids, look):
        stored = att._read_json(att._sidebar_path(self.tenant), None)
        if not isinstance(stored, dict):
            return
        doc = {k: v for k, v in stored.items() if k not in look}
        def rest(d):
            return [s for s in d.get("sections") or [] if not (isinstance(s, dict) and s.get("id") in ids)]
        doc["sections"] = rest(stored)
        att._write_sidebar(self.tenant, doc, stored)
        # the menu may have been published since: its entries would lead nowhere
        live = os.path.join(root, "live", "sidebar_config", "full_config.json")
        shown = att._read_json(live, None)
        if isinstance(shown, dict) and len(rest(shown)) != len(shown.get("sections") or []):
            write_json_atomic(live, {**shown, "sections": rest(shown)}, ensure_ascii=False, indent=2)

    def adopt_roles(self, theirs, journal, save):
        """True when "role1" means the same in the copy and here -- after taking the
        copy's names over, if this company still has the ones it was born with."""
        from .roles_pool import clamp_roles_config, default_roles_config
        from .tenant_settings import load_tenant_roles, save_tenant_roles

        def active(cfg):
            return {k: v.get("label") for k, v in cfg.items() if v.get("active")}
        here, theirs = load_tenant_roles(self.tenant), clamp_roles_config(theirs)
        if active(here) == active(theirs):
            return True
        if active(here) != active(clamp_roles_config(default_roles_config())):
            return False
        journal["rolesBefore"] = here
        save(journal)
        save_tenant_roles(self.tenant, theirs)
        return True

    def restore_roles(self, before):
        from .tenant_settings import save_tenant_roles
        save_tenant_roles(self.tenant, before)

    def adopt_boundary(self, journal, save):
        """True when "What a role sees" is on now. It is switched on only while the company
        has no account it would narrow (owners and designers are never narrowed)."""
        from . import widget_boundary
        from .tenant_users import list_tenant_users
        if widget_boundary.panel_enforced(self.tenant):
            return True
        users = list_tenant_users(self.tenant)
        if not users or any(u.get("active") and not u.get("designer") and "owner" not in (u.get("roles") or [])
                            for u in users):
            return False
        journal["boundarySet"] = True
        save(journal)
        widget_boundary.set_panel(self.tenant, True)
        return True

    def forget_boundary(self):
        from . import widget_boundary
        widget_boundary.set_panel(self.tenant, False)

    def set_table_roles(self, tid, roles):
        table_access.set_table_roles(self.tenant, tid, roles, self.login)

    def set_row_rule(self, tid, role, tree):
        from .row_scope_store import set_rule
        set_rule(self.tenant, tid, role, tree)

    def _forget_row_rules(self, tid):
        from .row_scope_store import rules_for_table, set_rule
        for role in list(rules_for_table(self.tenant, tid)):
            set_rule(self.tenant, tid, role, None)

    def adopt_people_table(self, tid, email_field, journal, save):
        if self.base.has_people_map(self.tenant):
            return
        journal["peopleSet"] = tid
        save(journal)
        self.base.set_people_map(self.tenant, tid, email_field)

    def forget_people_table(self, tid):
        self.base.clear_people_map(self.tenant, tid)

    # automations (T2632) ------------------------------------------------------
    # Created as drafts. Nothing here publishes, switches on or arms a test run, and a step
    # is saved only through the editor's own guards (router_automations.checked_service).
    def _flows(self):
        from . import router_automations as ra
        app = _br_j("/api/applications/%d/" % ra._resolve(self.tenant)["app_id"])
        return [w for w in (app.get("workflows") if isinstance(app, dict) else None) or [] if isinstance(w, dict)]

    def automation_names(self):
        return {str(w.get("name") or "").strip().casefold() for w in self._flows()}

    def max_automation_id(self):
        return max([int(w["id"]) for w in self._flows()] or [0])

    def list_automations(self):
        return [{"id": int(w["id"]), "name": w.get("name")} for w in self._flows()]

    def create_automation(self, name):
        """T2636: 423/429 is waited for on each request by itself, never on the whole: an
        automation that was made is not made again because what follows it was refused."""
        from . import router_automations as ra
        return int(ra.new_workflow(ra._resolve(self.tenant), self.tenant, name, br=_br_patient)["id"])

    def add_step(self, wf, kind, after=None, output=None, position=None):
        """A new, empty step. -> {"id", "service"}: the service Baserow made for it (its own
        type; for the mail step this installation's address and a new key)."""
        from . import router_automations as ra
        from .copy_automations_import import MAIL
        res = ra._resolve(self.tenant)
        flow = ra._assert_wf_in_tenant(wf, res["app_id"])
        where = {"reference_node_id": after, "output": output, "position": position}
        # T2636: only this one POST is sent again, and only after 423/429: both are said BEFORE
        # anything is written. After a 5xx or no answer the step may exist, so never then.
        node = _patiently(lambda: _strict("/api/automation/workflow/%d/nodes/" % int(wf), "POST", {
            "type": "http_request" if kind == MAIL else kind, **{k: v for k, v in where.items() if v is not None}}),
            server_errors=False)
        if kind == MAIL:            # fills the step made above; a refused try gives its key back
            node = _patiently(lambda: ra._materialize_email_node(
                res, self.tenant, int(wf), node, {"session": {"login": self.login}}, flow.get("name")), server_errors=False)
        return {"id": int(node["id"]), "service": node.get("service") or {}}

    def save_step(self, wf, node_id, service, label=None):
        """The settings of a step, through every guard a save in the editor passes. Refused:
        a guard or Baserow says no (4xx); the step keeps what it had."""
        from . import router_automations as ra
        res = ra._resolve(self.tenant)
        flow = ra._assert_wf_in_tenant(wf, res["app_id"])
        try:
            body = _patiently(lambda: ra.checked_service(res, self.tenant, flow, int(wf), int(node_id), service, bot=self._bot))
        except HTTPException as e:
            if 400 <= e.status_code < 500 and e.status_code not in (401, *_LATER):
                raise Refused(sentence(e.detail)) from e
            raise
        _patiently(lambda: _strict("/api/automation/node/%d/" % int(node_id), "PATCH",
                                   {"service": body, **({"label": label} if label else {})}), server_errors=False)

    def save_retry(self, wf, node_id, retry):
        """T2733: what the step does when it fails. Refused: Baserow 2, or not a setting."""
        from . import automation_retry as ret
        nodes = _patiently(lambda: _br_j("/api/automation/workflow/%d/nodes/" % int(wf)))
        node = next((x for x in nodes if x.get("id") == int(node_id)), None)
        try:
            want = ret.Retry.model_validate(retry)
            if node is not None and node.get("type") != "http_request":
                want.answers = None
            fields = ret.checked(want, node)
        except (HTTPException, ValueError) as e:
            raise Refused(str(getattr(e, "detail", "not a setting"))[:200]) from e
        _patiently(lambda: _strict("/api/automation/node/%d/" % int(node_id), "PATCH", fields), server_errors=False)

    def _bot(self, res, tenant, wf_id, name):
        """The integration of an automation's own account, looked up once per automation.
        T2636: the editor's own way (router_automations, T2635) reads one row, by name and
        within this company's application, so the upload needs no way of its own."""
        from . import router_automations as ra
        known = self.__dict__.setdefault("_bots", {})
        if wf_id not in known:
            known[wf_id] = ra._wf_bot_integration(res, tenant, wf_id, name)
        return known[wf_id]

    def delete_automation(self, wf):
        self.base.delete_automation(self.tenant, wf)

    # the panel's own rows ---------------------------------------------------
    def add_comments(self, rows):
        from .comments import ensure_comments_table, sanitize_body
        ensure_comments_table()
        conn = pg_connect()
        try:
            with conn, conn.cursor() as cur:
                new = {}
                for c in sorted(rows, key=lambda c: c["id"]):      # a reply is younger than what it answers
                    cur.execute("INSERT INTO panel.comments (tenant_id, table_id, row_id, author, body, parent_comment_id, "
                                "created_at, edited_at, resolved) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                                (self.tenant, c["table_id"], c["row_id"], c["author"], sanitize_body(str(c["body"] or "")[:_COMMENT_MAX]),   # T2704
                                 new.get(c.get("parent_comment_id")), c["created_at"], c.get("edited_at"), bool(c.get("resolved"))))
                    new[c["id"]] = cur.fetchone()[0]
        finally:
            conn.close()

    def add_rules(self, rules):
        from .router_notif_rules import _ensure
        conn = pg_connect()
        try:
            with conn, conn.cursor() as cur:
                _ensure(cur)
                for r in rules:
                    cur.execute("INSERT INTO panel.notif_rules (tenant_id, table_id, date_field_id, offsets, kind, recipient_mode, "
                                "recipient, active) VALUES (%s,%s,%s,%s,%s,%s,%s,false)",
                                (self.tenant, r["table_id"], r["date_field_id"], r["offsets"], r["kind"],
                                 r["recipient_mode"], r["recipient"]))
        finally:
            conn.close()

    def remove_rows_of(self, tables):
        for name in ("comments", "notif_rules"):
            if tables and self._query("SELECT to_regclass(%s)", "panel." + name)[0][0]:
                self._query(f"DELETE FROM panel.{name} WHERE tenant_id = %s AND table_id = ANY(%s)",  # noqa: S608
                            self.tenant, tables)

    def has_data(self):
        """Does the company have tables of its own already?"""
        hidden = hidden_table_ids(self.tenant)
        return any(i not in hidden for (i,) in self._query(
            "SELECT id FROM public.database_table WHERE database_id = ANY(%s) AND NOT trashed",
            [int(a) for a in tenant_app_ids(self.tenant)]))
