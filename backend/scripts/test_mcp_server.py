#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2379: the public MCP server (mcp/server.py) adds no permission of its own.

It runs here as a real process, over http, against a fake edablo that answers by
TOKEN: the token `anna` sees one table, `owner` two, `gone` is revoked (401). An MCP
client calls the tools. Every refusal has a control that passes.

  1. Each client's own token (no EDABLO_TOKEN): the answer follows the token of THAT
     request, also right after another token asked the same thing (the cache is per
     token); no token or a foreign one = 401 before any tool runs.
  2. One configured token: the endpoint exists only at /mcp/<secret>; without a secret
     the server does not start.
  3. A refusal of edablo (401, 403) reaches the assistant as an error; nothing is
     retried another way.
  4. Changes: preview first (nothing is sent), the write only with confirm=true;
     read-only mode does not offer the tools at all; the designer tools exist only in
     the designer scope.
  5. A filter edablo could not compile is an error and no search is sent.
  6. Files from disk only inside the configured folder.
  7. The executor of proposals (mcp/builder.py) on a fake: a failed step undoes the
     earlier ones; an unanswered write undoes nothing; an option in use is not removed.
"""
import asyncio
import base64
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SERVER = os.path.join(ROOT, "mcp", "server.py")
sys.path.insert(0, HERE)
from skip_policy import skip_import  # noqa: E402

try:
    sys.path.insert(0, os.path.join(ROOT, "mcp"))
    import builder  # noqa: E402
    from mcp import ClientSession  # noqa: E402
    from mcp.client.streamable_http import streamablehttp_client  # noqa: E402
except Exception as e:  # noqa: BLE001
    skip_import("test_mcp_server", e)

API_PORT, P_PASS, P_FIXED, P_RO, P_DES, P_ONE = 18970, 18971, 18972, 18973, 18974, 18975
SECRET = os.urandom(16).hex()      # the secret part of the address, made per run
TOK = {n: "edpat_" + (c * 12) + "_" + n for n, c in (("anna", "a"), ("owner", "b"), ("gone", "c"), ("late", "d"))}
calls = []          # (method, path, token name) of every request the fake edablo got
hops = []           # X-Forwarded-For of every request the fake edablo got (T2392)
passed = failed = 0


def check(name, ok, detail=""):
    global passed, failed
    passed += bool(ok)
    failed += not ok
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else "  -> " + str(detail)[:300]))


FIELDS = [{"id": "field_1", "title": "Name", "uidt": "SingleLineText", "primary": True},
          {"id": "field_2", "title": "Done", "uidt": "Checkbox"},
          {"id": "field_3", "title": "Files", "uidt": "Attachment"}]


def _h(ts, action, changes):
    return {"ts": ts, "action": action, "changes": changes}


# T2389, edablo_history_many at 2026-11-30 17:40: newest first, as the panel answers
HISTORY = {
    "1": [_h("2026-11-30T18:00:00+00:00", "update", {"field_1": {"old": "B", "new": "C"}}),
          _h("2026-11-30T09:00:00+00:00", "update", {"field_1": {"old": "A", "new": "B"}})],
    "2": [_h("2026-11-30T19:00:00+00:00", "update", {"field_1": {"old": "Y", "new": "Z"}}),
          _h("2026-11-30T18:00:00+00:00", "update", {"field_1": {"old": "X", "new": "Y"}})],
    "3": [],
    "4": [_h("2026-11-30T19:00:00+00:00", "update", {"field_1": {"old": None, "new": "N"}}),
          _h("2026-11-30T18:30:00+00:00", "create", {"row": {"field_2": True}})],
    "5": [_h("2026-11-30T18:00:00+00:00", "update", {"field_1": {"redacted": True}})],
}


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body):
        b = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _handle(self, method):
        tok = (self.headers.get("authorization") or "")[7:]
        who = next((n for n, t in TOK.items() if t == tok), "?")
        path = urlparse(self.path).path
        n = int(self.headers.get("content-length") or 0)
        if n:
            self.rfile.read(n)
        calls.append((method, path, who))
        hops.append(self.headers.get("x-forwarded-for"))
        if who in ("gone", "?") or (who == "late" and path != "/api/docs/page"):   # late: revoked after the gate asked
            return self._send(401, {"detail": "Token revoked or expired"})
        if path == "/api/docs/search":
            return self._send(200, {"query": "roles", "results": [{"path": "administration/roles.md", "title": "Roles"}]})
        if path == "/api/docs/page":
            return self._send(200, {"pages": [{"path": "overview.md", "title": "Overview"}]})
        if path == "/api/baserow/tables":
            ts = [{"id": "7", "title": "Orders"}] + ([{"id": "8", "title": "Salaries"}] if who == "owner" else [])
            return self._send(200, {"tables": ts})
        if path.startswith("/api/baserow/tables/8") and who != "owner":
            return self._send(403, {"detail": "This table is not available for your role"})
        if path.endswith("/fields"):
            return self._send(200, {"fields": FIELDS})
        if path == "/api/audit/record":
            rid = parse_qs(urlparse(self.path).query)["row_id"][0]
            return self._send(200, {"entries": HISTORY[rid], "has_more": False})
        if path.endswith(tuple(f"/data/{i}" for i in "2345")):
            return self._send(200, {"id": int(path[-1]), "Name": "now"})
        if path.startswith("/api/field-meta/"):
            return self._send(200, {"fields": {}})
        if path.endswith("/data/1"):
            if method == "PATCH" and who == "anna":
                return self._send(403, {"detail": "No access to one or more fields"})
            return self._send(200, {"id": 1, "Name": "A-1", "Done": False, "Files": []})
        if path.endswith("/data"):
            return self._send(200, {"list": [{"id": 1, "Name": "A-1"}], "total": 1})
        return self._send(404, {"detail": "no such route in the fake"})

    def do_GET(self):
        self._handle("GET")

    def do_PATCH(self):
        self._handle("PATCH")

    def do_POST(self):
        self._handle("POST")

    def do_DELETE(self):
        self._handle("DELETE")


def start(port, **env):
    e = dict(os.environ, EDABLO_URL=f"http://127.0.0.1:{API_PORT}", EDABLO_MCP_TRANSPORT="http",
             EDABLO_MCP_PORT=str(port), EDABLO_TOKEN="", EDABLO_TOKEN_FILE="", EDABLO_MCP_SECRET="",
             EDABLO_MCP_SCOPE="", EDABLO_MCP_READ_ONLY="", EDABLO_MCP_CONFIRM="", EDABLO_MCP_FILES_DIR="")
    e.update(env)
    return subprocess.Popen([sys.executable, SERVER], env=e, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def wait_up(port):
    for _ in range(100):
        try:
            if urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=1).status == 200:
                return True
        except OSError:
            time.sleep(0.1)
    return False


def status(url, headers=None):
    req = urllib.request.Request(url, data=b"{}", method="POST",
                                 headers={"content-type": "application/json", **(headers or {})})
    try:
        return urllib.request.urlopen(req, timeout=5).status
    except urllib.error.HTTPError as e:
        return e.code


async def session(url, token, fn, extra=None):
    hdr = {"Authorization": "Bearer " + token} if token else {}
    hdr.update(extra or {})
    async with streamablehttp_client(url, headers=hdr) as (r, w, _):
        async with ClientSession(r, w) as s:
            await s.initialize()
            return await fn(s)


async def call(url, token, tool, args=None, extra=None):
    async def go(s):
        res = await s.call_tool(tool, args or {})
        return res.isError, (res.content[0].text if res.content else "")
    return await session(url, token, go, extra)


async def tools(url, token):
    async def go(s):
        return sorted(t.name for t in (await s.list_tools()).tools)
    return await session(url, token, go)


async def texts(url, token):
    """(instructions, {tool: description}): everything the assistant reads before a call."""
    async with streamablehttp_client(url, headers={"Authorization": "Bearer " + token}) as (r, w, _):
        async with ClientSession(r, w) as s:
            first = await s.initialize()
            return first.instructions, {t.name: t.description for t in (await s.list_tools()).tools}


def sent(method, suffix):
    return [c for c in calls if c[0] == method and c[1].endswith(suffix)]


async def live():
    u = f"http://127.0.0.1:{P_PASS}/mcp"
    # 1. each client's own token
    err, a = await call(u, TOK["anna"], "edablo_tables")
    err2, o = await call(u, TOK["owner"], "edablo_tables")
    err3, a2 = await call(u, TOK["anna"], "edablo_tables")
    check("own token: anna sees one table", not err and "Orders" in a and "Salaries" not in a, a)
    check("CONTROL own token: the owner sees both", not err2 and "Salaries" in o, o)
    check("own token: anna still sees one right after the owner asked (cache per token)",
          not err3 and "Salaries" not in a2, a2)
    async def many(name):
        return [await call(u, TOK[name], "edablo_tables") for _ in range(8)]
    mixed = await asyncio.gather(many("anna"), many("owner"), many("anna"), many("owner"))
    check("own token: 32 interleaved calls of two people, nobody gets the other's answer",
          all("Salaries" not in t for _e, t in mixed[0] + mixed[2])
          and all("Salaries" in t for _e, t in mixed[1] + mixed[3]))
    check("no token = 401", status(u) == 401)
    check("a bearer that is not an edablo token = 401", status(u, {"Authorization": "Bearer abc"}) == 401)
    before = len(calls)
    status(u)
    check("...and nothing reached edablo", len(calls) == before)

    # T2392: edablo learns who the caller is. Before, every call arrived from this server
    # with no hop at all, so edablo counted every client's failed tokens as one address.
    hops.clear()
    await call(u, TOK["anna"], "edablo_tables")
    check("the caller's address goes on to edablo as the last hop",
          hops and all(h == "127.0.0.1" for h in hops), hops)
    hops.clear()
    await call(u, TOK["anna"], "edablo_tables", extra={"X-Forwarded-For": "203.0.113.9"})
    check("a hop the caller sent stays LEFT of the address it came from (edablo reads from the right)",
          hops and all(h == "203.0.113.9, 127.0.0.1" for h in hops), hops)
    hops.clear()
    await call(f"http://127.0.0.1:{P_FIXED}/mcp/{SECRET}", "", "edablo_tables")
    check("CONTROL the configured-token mode passes the address on too",
          hops and all(h == "127.0.0.1" for h in hops), hops)

    # the list of tables is never served from the cache: a token revoked a second ago
    # gets edablo's 401, not what it saw before
    calls.clear()
    await call(u, TOK["anna"], "edablo_tables")
    await call(u, TOK["anna"], "edablo_tables")
    check("edablo_tables asks edablo every time", len(sent("GET", "/api/baserow/tables")) == 2, calls)

    # 3. refusals of edablo pass through
    gone = {"Authorization": "Bearer " + TOK["gone"]}
    calls.clear()
    check("a revoked token: 401 before initialize or tools/list (T2477)", status(u, gone) == 401)
    check("...edablo was asked about the token, and for nothing else", calls == [("GET", "/api/docs/page", "gone")], calls)
    err, t = await call(u, TOK["late"], "edablo_tables")
    check("a token revoked a moment ago: the tool reports edablo's 401", err and "refuses the token" in t, t)
    err, t = await call(u, TOK["anna"], "edablo_search", {"table": "8"})
    check("a table outside the role: not found for anna", err and "no table 8" in t, t)
    err, t = await call(u, TOK["owner"], "edablo_search", {"table": "8"})
    check("CONTROL the owner searches it", not err and "A-1" in t, t)

    # 4. changes
    calls.clear()
    err, t = await call(u, TOK["owner"], "edablo_update", {"table": "7", "id": 1, "values": {"Name": "B"}})
    check("update without confirm: a preview, nothing saved", not err and '"saved": false' in t and not sent("PATCH", "/data/1"), t)
    err, t = await call(u, TOK["owner"], "edablo_update", {"table": "7", "id": 1, "values": {"Name": "B"}, "confirm": True})
    check("CONTROL update with confirm=true is sent as the owner", not err and sent("PATCH", "/data/1") == [("PATCH", "/api/baserow/tables/7/data/1", "owner")], t)
    calls.clear()
    err, t = await call(u, TOK["owner"], "edablo_update", {"table": "7", "id": 1, "values": {"Name": "B"}, "confirm": True})
    check("a preview is used up by its write", not err and '"saved": false' in t and not sent("PATCH", "/data/1"), t)
    err, t = await call(u, TOK["owner"], "edablo_update", {"table": "7", "id": 1, "values": {"Name": "C"}, "confirm": True})
    check("confirm=true for another change than the preview saves nothing", not err and '"saved": false' in t and not sent("PATCH", "/data/1"), t)
    err, t = await call(u, TOK["anna"], "edablo_update", {"table": "7", "id": 1, "values": {"Name": "B"}, "confirm": True})
    check("another person's preview does not count", not err and '"saved": false' in t and not sent("PATCH", "/data/1"), t)
    for tool, args, method in (("edablo_delete", {"table": "7", "id": 1}, "DELETE"),
                               ("edablo_create", {"table": "7", "values": {"Name": "N"}}, "POST")):
        err, t = await call(u, TOK["owner"], tool, dict(args, confirm=True))
        check(f"{tool}: confirm=true without a preview writes nothing",
              not err and '"saved": false' in t and not [c for c in calls if c[0] == method], t)
    err, t = await call(u, TOK["anna"], "edablo_update", {"table": "7", "id": 1, "values": {"Name": "B"}, "confirm": True})
    check("edablo's 403 on a write reaches the assistant", err and "Not allowed in edablo" in t, t)
    names = await tools(u, TOK["owner"])
    ro = await tools(f"http://127.0.0.1:{P_RO}/mcp", TOK["owner"])
    writes = {"edablo_create", "edablo_update", "edablo_update_many", "edablo_delete", "edablo_link",
              "edablo_file_put", "edablo_file_remove"}
    check("CONTROL the data scope offers the 7 tools that change data", writes <= set(names), names)
    check("read-only mode offers none of them", not writes & set(ro) and "edablo_search" in ro, ro)
    des = {"edablo_access", "edablo_pages", "edablo_docs", "edablo_propose", "edablo_apply", "edablo_undo"}
    check("the data scope has no designer tool", not des & set(names), names)
    fixed = f"http://127.0.0.1:{P_DES}/mcp/{SECRET}"
    check("CONTROL the designer scope has all six", des <= set(await tools(fixed, "")))
    err, t = await call(f"http://127.0.0.1:{P_RO}/mcp", TOK["owner"], "edablo_update", {"table": "7", "id": 1, "values": {"Name": "B"}, "confirm": True})
    check("read-only mode: calling a write tool by name fails", err, t)

    # T2571: EDABLO_MCP_CONFIRM=0 saves at once, and no text may promise a preview then
    one = f"http://127.0.0.1:{P_ONE}/mcp"
    held = writes - {"edablo_update_many"}
    said, about = await texts(u, TOK["owner"])
    said1, about1 = await texts(one, TOK["owner"])
    check("CONTROL two steps: the instructions and all six tools announce the preview",
          "returns a preview first" in said and all("Without confirm=true" in about[n] for n in held), about)
    check("one step: the instructions say that changes are saved at once",
          "saved AT ONCE" in said1 and "returns a preview first" not in said1, said1)
    check("one step: none of the six tools promises a preview, each says it saves at once",
          [n for n in sorted(held) if "saved AT ONCE" not in about1[n] or "Without" in about1[n] or "returns a preview" in about1[n]] == [], about1)
    check("one step: edablo_update_many still asks for confirm=true, and says so",
          about1["edablo_update_many"] == about["edablo_update_many"] and "ALWAYS two steps" in about1["edablo_update_many"])
    calls.clear()
    err, t = await call(one, TOK["owner"], "edablo_update", {"table": "7", "id": 1, "values": {"Name": "B"}})
    check("one step: the first call saves, and its answer is no preview",
          not err and len(sent("PATCH", "/data/1")) == 1 and "preview" not in t and "Nothing was saved" not in t, t)
    calls.clear()
    err, t = await call(one, TOK["owner"], "edablo_update_many", {"table": "7", "rows": [{"id": 1, "values": {"Name": "Y"}}], "confirm": True})
    check("one step: edablo_update_many with confirm=true and no preview sends nothing", not sent("PATCH", "/data/1"), t)
    err, t = await call(one, TOK["owner"], "edablo_update_many", {"table": "7", "rows": [{"id": 1, "values": {"Name": "Z"}}]})
    check("one step: edablo_update_many without confirm sends nothing", not sent("PATCH", "/data/1"), t)

    err, t = await call(u, TOK["anna"], "edablo_manual", {"query": "roles"})
    check("edablo_manual searches the manual with the caller's token",
          not err and "administration/roles.md" in t and sent("GET", "/api/docs/search")[-1][2] == "anna", t)
    err, t = await call(u, TOK["late"], "edablo_manual", {"query": "roles"})
    check("...and a revoked token gets no manual either", err and "refuses the token" in t, t)

    # T2389: the values of many records at a past moment
    past = {"table": "7", "ids": [1, 2, 3, 4, 5, 6], "fields": ["Name"], "before": "2026-11-30 17:40"}
    err, t = await call(u, TOK["owner"], "edablo_history_many", past)
    d = {} if err else json.loads(t)
    got = {r["id"]: (r["values"].get("Name"), r["source"]["Name"]) for r in d.get("records", [])}
    check("history_many: last change before, first change after, unchanged, created later",
          [got.get(i) for i in (1, 2, 3, 4)] == [("B", "history"), ("X", "next_change"),
                                                 ("now", "unchanged"), (None, "created_later")], t)
    check("...a field hidden from the role is named hidden, never an empty value", got.get(5) == (None, "hidden"), t)
    check("...a record that cannot be read is an error of its own", [e["id"] for e in d.get("errors", [])] == [6], t)
    err, t = await call(u, TOK["owner"], "edablo_history_many", dict(past, before="30.11.2026"))
    check("...a moment in another format is refused", err and "YYYY-MM-DD" in t, t)
    err, t = await call(u, TOK["anna"], "edablo_history_many", dict(past, table="8"))
    check("...and a table closed to the role stays closed", err, t)

    # 5. filters
    calls.clear()
    err, t = await call(u, TOK["owner"], "edablo_search", {"table": "7", "filters": [{"field": "Done", "op": ">", "value": 1}]})
    check("an operator the field does not take is an error and no search is sent",
          err and "does not work" in t and not sent("GET", "/data"), t)
    err, t = await call(u, TOK["owner"], "edablo_search", {"table": "7", "filters": [{"field": "Done", "op": "=", "value": True}]})
    check("CONTROL a valid filter searches", not err and len(sent("GET", "/data")) == 1, t)

    # 6. files from disk
    args = {"table": "7", "id": 1, "field": "Files", "filename": "x.txt", "path": "../../etc/passwd"}
    err, t = await call(u, TOK["owner"], "edablo_file_put", args)
    check("a path is refused when no folder is configured", err and "may not read files" in t, t)
    err, t = await call(fixed, "", "edablo_file_put", args)
    check("a path outside the configured folder is refused", err and "no file" in t, t)
    err, t = await call(fixed, "", "edablo_file_put", dict(args, path="ok.txt"))
    check("CONTROL a file inside it gives a preview", not err and '"op": "file_put"' in t, t)
    # T2501: mcp 1.30 refuses a request over 4 MiB unless told otherwise; the tool promises 50 MB
    big = base64.b64encode(b"x" * (6 * 1024 * 1024)).decode()
    try:
        err, t = await call(fixed, "", "edablo_file_put", dict(args, path="", content_base64=big))
    except Exception as e:  # noqa: BLE001
        err, t = True, repr(e)
    check("a 6 MB file sent as base64 reaches the tool", not err and '"size": 6291456' in t, t)

    # 2. one configured token
    check("configured token: the bare /mcp does not exist", status(f"http://127.0.0.1:{P_FIXED}/mcp") == 404)
    check("configured token: a wrong secret is 404", status(f"http://127.0.0.1:{P_FIXED}/mcp/{SECRET}x") == 404)
    err, t = await call(f"http://127.0.0.1:{P_FIXED}/mcp/{SECRET}", "", "edablo_tables")
    check("CONTROL the secret address works as the token's person", not err and "Salaries" not in t and "Orders" in t, t)


class FakeApi:
    """The routes the executor uses, enough to apply a field and a page."""

    def __init__(self, fail_on=None, unknown=False):
        self.fail_on, self.unknown, self.log = fail_on, unknown, []

    def __call__(self, method, path, body=None, params=None, headers=None):
        self.log.append((method, path))
        if self.fail_on and method == self.fail_on[0] and path == self.fail_on[1]:
            e = RuntimeError("boom")
            e.outcome_unknown = self.unknown
            raise e
        if method == "POST" and path == "/api/raw/tables/7/fields":
            return {"id": 55, "name": "Note", "type": "text"}
        if path.endswith("/usage"):
            return {"checkable": True, "rows_with_value": 0}
        if method == "GET" and path.startswith("/api/page-config/"):
            return {"_missing": True}
        if method == "POST" and path.startswith("/api/page-config/"):
            return {"_rev": 1}
        if method == "GET" and path == "/api/raw/tables/7/fields/9":
            return {"id": 9, "name": "Status", "type": "single_select",
                    "select_options": [{"id": 1, "value": "Open", "color": "blue"},
                                       {"id": 2, "value": "Closed", "color": "red"}]}
        if method == "GET" and path == "/api/baserow/tables/7/data":
            return {"list": [{"id": 1, "Status": {"value": "Open"}}], "total": 1}
        return {}


def executor():
    prop = {"ops": [{"kind": "field.create", "target": {"tableId": 7}, "payload": {"name": "Note", "type": "text"}},
                    {"kind": "page.create", "target": {"pageId": "p1"}, "payload": {"widgets": []}}]}
    api = FakeApi()
    res = builder.apply_ops(api, prop)
    check("CONTROL both steps apply and each leaves its inverse",
          res["ok"] and [i["kind"] for i in res["inverse_ops"]] == ["field.delete_if_empty", "page.delete_orphan"], res)
    api = FakeApi(fail_on=("POST", "/api/page-config/p1"))
    res = builder.apply_ops(api, prop)
    check("a failed step 2 deletes the field step 1 made",
          not res["ok"] and res["rolledBack"] == 1 and ("DELETE", "/api/raw/tables/7/fields/55") in api.log, res)
    api = FakeApi(fail_on=("POST", "/api/page-config/p1"), unknown=True)
    res = builder.apply_ops(api, prop)
    check("an unanswered step 2 undoes nothing and keeps step 1 for undo",
          res.get("unknown") and len(res["kept_inverse_ops"]) == 1 and not [c for c in api.log if c[0] == "DELETE"], res)
    try:
        builder.select_plan(FakeApi(), 7, 9, {"select_options": [{"value": "Closed"}]})
        refused = False
    except builder.SelectRefused as e:
        refused = "Open" in str(e)
    check("options: dropping one that a record uses is refused", refused)
    payload, rep = builder.select_plan(FakeApi(), 7, 9, {"select_options": [{"value": "open"}, {"value": "New"}]})
    check("CONTROL options: an unused one may go, a kept one keeps its id",
          payload["select_options"][0].get("id") == 1 and rep["removed_empty"] == ["Closed"] and rep["added"] == ["New"], payload)
    check("kinds outside the list are not applied here",
          builder.unsupported({"ops": [{"kind": "row.create"}, {"kind": "page.save"}]}) == ["row.create"])


def main():
    import tempfile
    api = ThreadingHTTPServer(("127.0.0.1", API_PORT), Fake)
    threading.Thread(target=api.serve_forever, daemon=True).start()
    files = tempfile.mkdtemp(prefix="t2379mcp")
    with open(os.path.join(files, "ok.txt"), "w") as fh:
        fh.write("hello")
    procs = [start(P_PASS), start(P_RO, EDABLO_MCP_READ_ONLY="1"), start(P_ONE, EDABLO_MCP_CONFIRM="0"),
             start(P_FIXED, EDABLO_TOKEN=TOK["anna"], EDABLO_MCP_SECRET=SECRET),
             start(P_DES, EDABLO_TOKEN=TOK["owner"], EDABLO_MCP_SECRET=SECRET, EDABLO_MCP_SCOPE="designer",
                   EDABLO_MCP_FILES_DIR=files)]
    try:
        up = all(wait_up(p) for p in (P_PASS, P_RO, P_FIXED, P_DES, P_ONE))
        check("the four servers start", up, [p.poll() for p in procs])
        if up:
            asyncio.run(live())
        bad = start(18975, EDABLO_TOKEN=TOK["anna"])
        check("a configured token without a secret address: the server refuses to start",
              bad.wait(timeout=20) == 2 and b"EDABLO_MCP_SECRET" in bad.stderr.read())
        bad = start(18975, EDABLO_MCP_TRANSPORT="stdio")
        check("stdio without a token: the server refuses to start", bad.wait(timeout=20) == 2)
        executor()
    finally:
        for p in procs:
            p.terminate()
        api.shutdown()
    print(f"\n{passed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
