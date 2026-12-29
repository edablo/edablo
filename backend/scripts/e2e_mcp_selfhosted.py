#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2379: end-to-end proof on a RUNNING self-hosted installation with the `mcp` profile.

Token -> MCP server -> edablo, as two people: the owner (a designer token) and Anna (a
data token, a role that may not open one table, may not see one field and may not
change another). Every refusal has a control that passes. Not run by CI: it needs the
compose stack. It changes the installation it is pointed at; use a throwaway one.

  E2E_PANEL=http://127.0.0.1:18080  E2E_MCP=http://127.0.0.1:18090/mcp \\
  E2E_ADMIN_EMAIL=admin@example.com  E2E_ADMIN_PASSWORD_FILE=/path/to/file \\
  E2E_COMPOSE="docker compose -p t2379"  E2E_INSTALL_DIR=/path/to/install \\
  python3 backend/scripts/e2e_mcp_selfhosted.py

The MCP server must run with EDABLO_MCP_SCOPE=designer and without EDABLO_MCP_TOKEN
(every client sends its own token), so one server answers both people.
"""
import asyncio
import json
import os
import re
import shlex
import subprocess
import sys
import traceback
import time

import requests
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

PANEL = os.environ.get("E2E_PANEL", "http://127.0.0.1:18080").rstrip("/")
MCP = os.environ.get("E2E_MCP", "http://127.0.0.1:18090/mcp")
ADMIN = os.environ.get("E2E_ADMIN_EMAIL", "admin@example.com")
COMPOSE = shlex.split(os.environ.get("E2E_COMPOSE", "docker compose"))
INSTALL = os.environ.get("E2E_INSTALL_DIR", ".")
RUN = os.urandom(2).hex()          # a rerun on the same installation makes its own names
ANNA = f"anna-{RUN}@example.com"
T_ORDERS, T_SALARIES = f"Orders {RUN}", f"Salaries {RUN}"
passed = failed = 0


def check(name, ok, detail=""):
    global passed, failed
    passed += bool(ok)
    failed += not ok
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else "  -> " + str(detail)[:600]), flush=True)
    return ok


def cli(*args):
    """`edablo <args>` in the panel container -> (exit code, stdout, stderr)."""
    r = subprocess.run([*COMPOSE, "exec", "-T", "panel", "edablo", *args], cwd=INSTALL,
                       capture_output=True, text=True, timeout=120)
    return r.returncode, r.stdout.strip(), r.stderr.strip()


def token_of(out):
    m = re.search(r"^edpat_[0-9a-f]{12}_\S+$", out, re.M)
    return m.group(0) if m else ""


def api(tok, method, path, **kw):
    return requests.request(method, PANEL + path, headers={"Authorization": "Bearer " + tok}, timeout=60, **kw)


async def _session(token, fn):
    async with streamablehttp_client(MCP, headers={"Authorization": "Bearer " + token}) as (r, w, _):
        async with ClientSession(r, w) as s:
            await s.initialize()
            return await fn(s)


def tool(token, name, **args):
    """-> (is_error, parsed JSON or text)."""
    async def go(s):
        res = await s.call_tool(name, args)
        text = res.content[0].text if res.content else ""
        try:
            return res.isError, json.loads(text)
        except ValueError:
            return res.isError, text
    return asyncio.run(_session(token, go))


def refused(token, name, **args):
    """A revoked token: the gate's 401 (T2477), or, up to a minute after the last good check,
    the tool's own "refuses the token"."""
    try:
        err, t = tool(token, name, **args)
    except BaseExceptionGroup as e:
        return "401" in "".join(traceback.format_exception(e)), "gate"
    return err and "refuses the token" in str(t), t


def tools(token):
    async def go(s):
        return sorted(t.name for t in (await s.list_tools()).tools)
    return asyncio.run(_session(token, go))


def write(tok, name, **args):
    """The two steps of a change: the preview, then the same call with confirm=true."""
    err, p = tool(tok, name, **args)
    return (err, p) if err else tool(tok, name, **args, confirm=True)


def apply(tok, summary, ops):
    err, p = tool(tok, "edablo_propose", proposal={"summary": summary, "risk": "low", "ops": ops})
    if err:
        return False, p
    err, a = tool(tok, "edablo_apply", proposal_id=p["proposal_id"], confirm=True)
    return (not err and a.get("applied") is True), a


def main():
    with open(os.environ["E2E_ADMIN_PASSWORD_FILE"], encoding="utf-8") as fh:
        admin_pw = fh.read().strip()
    owner = requests.Session()
    r = owner.post(PANEL + "/api/auth/login", data={"username": ADMIN, "password": admin_pw}, timeout=60)
    if not check("the owner signs in to the panel", r.status_code == 200, r.text):
        return 1
    # The session cookie is Secure; over plain http on a test port it is sent by hand.
    owner.headers["Cookie"] = "; ".join(f"{c.name}={c.value}" for c in owner.cookies)
    owner.headers["Origin"] = PANEL
    owner.cookies.clear()

    # ── the designer-token command ────────────────────────────────────────────
    code, out, errt = cli("designer-token", "create", "e2e-build", "--days", "7")
    D = token_of(out)
    check("designer-token create prints a token once", code == 0 and D, errt)
    d_id = D.split("_")[1] if D else ""
    code, out, errt = cli("designer-token", "list")
    check("designer-token list shows it as active, without the secret",
          code == 0 and re.search(rf"^{d_id}\s+active\s+{re.escape(ADMIN)}", out, re.M) and D not in out, out + errt)
    code, out, errt = cli("designer-token", "create", "nobody", "nobody@example.com")
    check("designer-token create for an unknown account makes nothing", code == 1 and not token_of(out), out + errt)
    code, out, errt = cli("designer-token", "create", "forever", "--days", "0")
    check("designer-token create without an end date is refused", code == 2 and not token_of(out), out + errt)

    # ── the owner builds through MCP (designer tools) ─────────────────────────
    names = tools(D)
    check("the server offers the data and the designer tools", {"edablo_search", "edablo_propose", "edablo_apply"} <= set(names), names)
    err, docs = tool(D, "edablo_docs")
    check("edablo_docs lists the building guide", not err and docs, docs)
    first = [{"kind": "table.create", "method": "POST", "endpoint": "/api/raw/tables",
              "target": {"new": "E2E Early"}, "payload": {"name": "E2E Early"}}]
    err, t = tool(D, "edablo_propose", proposal={"summary": "too early", "risk": "low", "ops": first})
    if owner.get(PANEL + "/api/ai/settings", timeout=60).json().get("enabled"):
        print("NOTE  AI is already on here (not a fresh installation): the refusal before the switch is not shown")
    else:
        check("before the owner switches AI on in Workspace > AI, a proposal is refused", err and "turned off" in str(t), t)
    r = owner.put(PANEL + "/api/ai/settings", json={"enabled": True}, timeout=60)
    check("the owner switches AI on", r.status_code == 200, r.text)
    ok, a = apply(D, "Orders table", [{"kind": "table.create", "method": "POST", "endpoint": "/api/raw/tables",
                                       "target": {"new": T_ORDERS}, "payload": {"name": T_ORDERS}}])
    check("propose + apply: a table is created", ok, a)
    ok, a = apply(D, "Salaries table", [{"kind": "table.create", "method": "POST", "endpoint": "/api/raw/tables",
                                         "target": {"new": T_SALARIES}, "payload": {"name": T_SALARIES}}])
    check("propose + apply: a second table", ok, a)
    err, sch = tool(D, "edablo_schema")
    by = {t["name"]: t for t in (sch.get("tables") or [])} if not err else {}
    if not check("edablo_schema shows both tables", T_ORDERS in by and T_SALARIES in by, sch):
        return 1
    orders, salaries = by[T_ORDERS]["tableId"], by[T_SALARIES]["tableId"]
    fields_url = "/api/raw/tables/{table_id}/fields"   # the contract names the route; the target names the table
    ok, a = apply(D, "Fields of Orders", [
        {"kind": "field.create", "method": "POST", "endpoint": fields_url, "target": {"tableId": orders},
         "payload": {"name": n, "type": "text"}} for n in ("Status", "Margin")])
    check("propose + apply: two fields", ok, a)
    err, sch = tool(D, "edablo_schema", table=str(orders))
    fid = {f["name"]: f["id"] for f in sch["tables"][0]["fields"]} if not err else {}
    primary = next((f["name"] for f in sch["tables"][0]["fields"] if f.get("primary")), "") if not err else ""
    check("the new fields are in the schema", {"Status", "Margin"} <= set(fid) and primary, sch)

    # A person who is not the owner reaches only the tables of the pages on their menu:
    # the assistant builds a page with the table and lists it, the owner publishes.
    page = f"e2e-orders-{RUN}"
    err, menu = tool(D, "edablo_pages", kind="sidebar_config")
    sections = list(((menu.get("config") or menu) or {}).get("sections") or []) if not err else []
    sections.append({"id": f"sec_e2e_{RUN}", "label": "E2E", "subs": [{"id": page, "label": T_ORDERS}]})
    ok, a = apply(D, "A page with the orders, listed in the menu", [
        {"kind": "page.create", "method": "POST", "endpoint": "/api/page-config/{page_id}", "target": {"pageId": page},
         "payload": {"pageId": page, "_v": 3, "views": [{"id": "v_" + page, "label": T_ORDERS, "sections": [
             {"id": "s_" + page, "header": {"visible": False, "title": "", "frameStyle": "none", "bgColor": "none", "buttons": []},
              "body": {"kind": "composer", "layout": [
                  {"id": "w_orders", "type": "table", "x": 0, "y": 0, "w": 24, "h": 20, "_v": 2, "config": {},
                   "shared": {"databaseId": "baserow", "tableId": str(orders),
                              "developerFilter": {"logicalOperator": "and", "conditions": []}},
                   "views": [{"viewId": "v_grid", "name": "Grid", "type": "table", "sort": [], "group": [],
                              "typeConfig": {}}],
                   "viewAccess": {"defaultViewId": "v_grid", "allowUserSwitch": False}}]}}]}]}},
        {"kind": "sidebar.save", "method": "POST", "endpoint": "/api/sidebar/config/full", "target": {"menu": "sidebar"},
         "payload": {"sections": sections}}])
    check("propose + apply: a page with the table, listed in the menu (draft)", ok, a)
    r = api(D, "POST", "/api/interface/publish", json={})
    check("the designer token cannot publish", r.status_code == 403, r.status_code)
    r = owner.post(PANEL + "/api/interface/publish", json={}, timeout=120)
    check("the owner publishes in the panel", r.status_code == 200, r.text)

    err, c = tool(D, "edablo_create", table=str(orders), values={primary: "ORD-1", "Status": "new", "Margin": "42"})
    check("create without confirm is a preview; nothing is saved", not err and c.get("saved") is False, c)
    err, c = tool(D, "edablo_create", table=str(orders), values={primary: "ORD-1", "Status": "new", "Margin": "42"}, confirm=True)
    rid = (c.get("created") or {}).get("id") if not err else None
    check("create with confirm saves the record", rid is not None, c)
    err, c = write(D, "edablo_create", table=str(salaries), values={"Name": "Top secret"})
    err, s = tool(D, "edablo_search", table=str(salaries))
    check("the owner reads the second table", not err and s.get("total", 0) >= 1, s)

    # ── Anna: a role that may not open Salaries, not see Margin, not change Status ──
    roles = owner.get(PANEL + "/api/roles", timeout=60).json()
    active = [r for r in (roles.get("active") or []) if r != "owner"]
    if len(active) < 2:
        print("roles payload:", json.dumps(roles)[:400])
    role_anna, role_other = active[0], active[1]
    tenant = owner.get(PANEL + "/api/auth/me", timeout=60).json().get("tenant_id")
    r = owner.post(PANEL + "/api/provision/user", timeout=120,
                   json={"tenant_id": tenant, "email": ANNA, "roles": [role_anna], "name": "Anna"})
    inv = r.json().get("inviteToken") if r.status_code == 200 else None
    check("the owner adds Anna", bool(inv), r.text)
    r = requests.post(PANEL + f"/api/auth/invite/{inv}", json={"new_password": "e2e-" + os.urandom(6).hex()}, timeout=60)
    check("Anna activates her account", r.status_code == 200, r.text)
    # A table the panel creates is the owner's alone until the owner opens it
    # ("Who can see this table"): Orders for both roles, Salaries for the other one.
    r = owner.put(PANEL + f"/api/table-access/{orders}", json={"roles": [role_anna, role_other]}, timeout=60)
    r2 = owner.put(PANEL + f"/api/table-access/{salaries}", json={"roles": [role_other]}, timeout=60)
    check("the owner opens Orders to Anna's role and Salaries to another role only",
          r.status_code == 200 and r2.status_code == 200, r.text + r2.text)
    env = owner.get(PANEL + f"/api/field-meta/{orders}", timeout=60).json()
    fmeta = dict(env.get("fields") or {})
    fmeta[fid["Margin"]] = dict(fmeta.get(fid["Margin"]) or {}, roleAccess=[role_other])
    fmeta[fid["Status"]] = dict(fmeta.get(fid["Status"]) or {}, editRoles=[role_other])
    r = owner.put(PANEL + f"/api/field-meta/{orders}", json=dict(env, fields=fmeta), timeout=60)
    check("Margin is hidden from Anna's role and Status is read-only for it", r.status_code == 200, r.text)

    code, out, errt = cli("api-token", "e2e-anna", ANNA)
    A = token_of(out)
    check("api-token makes Anna's data token", code == 0 and A, errt)

    # ── what Anna's token sees and changes through MCP ────────────────────────
    # edablo keeps what a role reaches for up to 30 s; the publish above is that fresh
    for _ in range(9):
        err, t = tool(A, "edablo_tables")
        seen = [x["name"] for x in t.get("tables", [])] if not err else []
        if T_ORDERS in seen:
            break
        time.sleep(5)
    check("Anna: the closed table is not in the list", T_ORDERS in seen and T_SALARIES not in seen, t)
    err, t = tool(D, "edablo_tables")
    check("CONTROL owner: both tables are in the list",
          not err and {T_ORDERS, T_SALARIES} <= {x["name"] for x in t["tables"]}, t)
    err, t = tool(A, "edablo_search", table=str(salaries))
    check("Anna: searching the closed table by id is refused", err, t)
    r = api(A, "GET", f"/api/baserow/tables/{salaries}/data")
    check("Anna: the same straight at the API is refused by edablo", r.status_code in (403, 404), r.status_code)
    err, rec = tool(A, "edablo_record", table=str(orders), id=rid)
    check("Anna: the record comes without the hidden field",
          not err and "Margin" not in rec["record"] and rec["record"].get("Status") == "new", rec)
    err, rec = tool(D, "edablo_record", table=str(orders), id=rid)
    check("CONTROL owner: the same record has it", not err and rec["record"].get("Margin") == "42", rec)
    err, t = tool(A, "edablo_search", table=str(orders), filters=[{"field": "Margin", "op": "=", "value": "42"}])
    check("Anna: a filter on the hidden field is refused, not answered", err, t)
    err, t = write(A, "edablo_update", table=str(orders), id=rid, values={"Margin": "1"})
    check("Anna: writing the hidden field is refused", err, t)
    err, t = write(A, "edablo_update", table=str(orders), id=rid, values={"Status": "hacked"})
    check("Anna: changing the read-only field is refused by edablo", err, t)
    err, t = write(A, "edablo_update", table=str(orders), id=rid, values={primary: "ORD-1a"})
    check("CONTROL Anna: a field she may edit is saved", not err and t.get("changed"), t)
    err, rec = tool(D, "edablo_record", table=str(orders), id=rid)
    check("...and the refused values never arrived",
          not err and rec["record"].get("Status") == "new" and rec["record"].get("Margin") == "42"
          and rec["record"].get(primary) == "ORD-1a", rec)
    err, h = tool(D, "edablo_history", table=str(orders), id=rid)
    whos = {e.get("who") for e in h.get("entries", [])} if not err else set()
    check("the history names each person", {ANNA, ADMIN} <= whos, h)
    err, h = tool(A, "edablo_history", table=str(orders), id=rid)
    check("Anna: the history hides the value of the hidden field", not err and '"42"' not in json.dumps(h), h)

    # T2389: the same history, read for many records at a moment after all the changes
    soon = time.strftime("%Y-%m-%d %H:%M", time.gmtime(time.time() + 120))
    ask = dict(table=str(orders), ids=[rid], fields=[primary, "Margin"], before=soon)
    err, h = tool(D, "edablo_history_many", **ask)
    v = h["records"][0]["values"] if not err and h.get("records") else {}
    check("history_many gives the owner both values", v.get(primary) == "ORD-1a" and v.get("Margin") == "42", h)
    err, h = tool(A, "edablo_history_many", **dict(ask, fields=[primary]))
    check("...and Anna the field she sees",
          not err and h["records"][0]["values"].get(primary) == "ORD-1a", h)
    err, h = tool(A, "edablo_history_many", **ask)
    check("...but never the value of the hidden one", "42" not in json.dumps(h), h)

    # T2389: a public form of a self-hosted installation carries the attribution
    r = owner.post(PANEL + "/api/public-links", timeout=60, json={
        "tableId": orders, "mode": "create", "editableFields": [primary, "Status"], "label": "E2E form"})
    link = r.json().get("url") if r.status_code == 200 else ""
    check("the owner makes a public link", bool(link), r.text)
    r = requests.get(PANEL + "/api/public-form/" + link.rsplit("/", 1)[-1], timeout=60)
    check("the form says: show the attribution line", r.status_code == 200 and r.json().get("attribution") is True, r.text)
    print("FORM ", link)

    # ── scope: a data token cannot build, and no token reaches administration ──
    err, t = tool(A, "edablo_propose", proposal={"summary": "x", "risk": "low", "ops": [
        {"kind": "table.create", "method": "POST", "endpoint": "/api/raw/tables", "target": {"new": "Nope"}, "payload": {"name": "Nope"}}]})
    check("Anna: a proposal through the designer tools is refused by edablo", err and "Not allowed" in str(t), t)
    for who, tok in (("Anna", A), ("owner's designer token", D)):
        for method, path in (("GET", "/api/provision/users"), ("POST", "/api/interface/publish"),
                             ("GET", "/api/personal-tokens"), ("PUT", "/api/roles"),
                             ("PUT", f"/api/table-access/{salaries}")):
            r = api(tok, method, path, json={})
            check(f"{who}: {method} {path} is 403", r.status_code == 403, r.status_code)
    r = api(A, "POST", "/api/raw/tables", json={"name": "Nope"})
    check("Anna: a build route is 403 for a data token", r.status_code == 403, r.status_code)
    r = api(D, "GET", "/api/raw/tables")
    check("CONTROL owner's designer token: the build read is 200", r.status_code == 200, r.status_code)
    r = owner.get(PANEL + "/api/provision/users", timeout=60)
    check("CONTROL the owner's browser session reads the users", r.status_code == 200, r.status_code)

    # ── revoked = 401 ─────────────────────────────────────────────────────────
    rows = owner.get(PANEL + "/api/personal-tokens", timeout=60).json()
    rows = rows.get("tokens", rows) if isinstance(rows, dict) else rows
    a_id = A.split("_")[1]
    check("the panel lists both tokens with their kind",
          {(x["id"], x.get("scope")) for x in rows} >= {(a_id, "data"), (d_id, "designer")}, rows)
    r = owner.delete(PANEL + f"/api/personal-tokens/{a_id}", timeout=60)
    check("the owner revokes Anna's token in the panel", r.status_code == 200, r.text)
    r = api(A, "GET", "/api/baserow/tables")
    check("Anna's revoked token: 401 at the API", r.status_code == 401, r.status_code)
    no, t = refused(A, "edablo_tables")
    check("Anna's revoked token: refused through MCP", no, t)
    code, out, errt = cli("designer-token", "revoke", d_id)
    check("designer-token revoke", code == 0, out + errt)
    r = api(D, "GET", "/api/baserow/tables")
    check("the revoked designer token: 401 at the API", r.status_code == 401, r.status_code)
    no, t = refused(D, "edablo_record", table=str(orders), id=rid)
    check("the revoked designer token: refused through MCP", no, t)
    code, out, errt = cli("designer-token", "list")
    check("designer-token list shows it as revoked", re.search(rf"^{d_id}\s+revoked", out, re.M), out)
    code, out, errt = cli("designer-token", "revoke", d_id)
    check("revoking it twice changes nothing and says so", code == 1, out + errt)
    r = requests.post(MCP, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, timeout=30)
    check("MCP without any token: 401", r.status_code == 401, r.status_code)

    print(f"\n{passed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
