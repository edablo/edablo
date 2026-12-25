#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_action_webhook_guard.py -- T2405 (Gemini audit part 5).

  1. /api/actions/fire-url fires a CELL ({tableId,rowId,fieldId}), never a URL
     from the body; only webhookSilent fields; editRoles respected.
  2. /api/actions/run refuses a page button whose page/widget the role may not open.
  3. every call that carries X-EDABLO-Secret does not follow redirects.
  4. the n8n payload's tableId/fields are server-derived (foreign table dropped,
     fields = the caller's own row read, never the client's copy).
  5. thumbnails/previews are Cache-Control: private.

Every case fails in the PERMISSIVE direction if it regresses, so each one also
asserts that the network was (or was not) touched.

    python3 backend/scripts/test_action_webhook_guard.py
"""
import os
import sys
import types

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from backend.scripts.skip_policy import skip_import  # noqa: E402

try:
    from fastapi import HTTPException
    import backend.router_actions as ra
    import backend.action_webhook_guard as g
    import backend.permissions as perms
    import backend.permissions_common as pc
    import backend.permissions_fields as pf
    import backend.pg as pgmod
    import backend.schema_lookup as sl
    import backend.public_demo as demo
except Exception as exc:                                  # pragma: no cover
    skip_import("test_action_webhook_guard", exc)

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS  " if cond else "FAIL  ") + name + ("" if cond else "  " + str(detail)))


def status_of(fn):
    try:
        fn()
    except HTTPException as e:
        return e.status_code
    return 200


# ── fakes ────────────────────────────────────────────────────────────────
CALLS = []


class _Resp:
    status_code = 200
    text = '{"ok":true}'

    def json(self):
        return {"ok": True}


def _fake_get(url, **kw):
    CALLS.append(("GET", url, kw))
    return _Resp()


def _fake_post(url, **kw):
    CALLS.append(("POST", url, kw))
    return _Resp()


sys.modules["requests"] = types.SimpleNamespace(get=_fake_get, post=_fake_post,
                                                RequestException=Exception)

OWN_TABLES = {1272, 938}
TENANT = "t_own"


def _tenant_check(tid, tenant_id):
    if int(tid) not in OWN_TABLES or tenant_id != TENANT:
        raise HTTPException(status_code=404, detail="Table not found")


g.require_table_in_tenant = _tenant_check
demo.refuse_outbound = lambda ctx: None

FM = {"field_15680": {"webhookSilent": True},
      "field_15681": {"webhookSilent": True, "editRoles": ["role9"]},
      "field_15682": {}}
pc._field_meta_fields = lambda tid, ten=None: FM if int(tid) == 1272 else {}
pf.edit_blocked_cols_for_request = lambda ctx, tid: (
    set() if "role9" in ctx["user"]["roles"] else {c for c, e in FM.items() if e.get("editRoles")})


class _Conn:
    def cursor(self):
        return None

    def close(self):
        pass


pgmod.pg_connect = lambda: _Conn()
sl.field_catalog = lambda cur, tid: [(15680, "Generuj", None), (15681, "Wyslij", None),
                                     (15682, "Zwykly", None), (15690, "Evil", None)]
GOOD = "https://n8n.example.com/webhook/edablo-rozliczenie-miesiaca?tableId=1272&rowId=7"
ROW = {"id": 7, "uuid": "u-7", "Generuj": {"url": GOOD, "label": "Generuj"},
       "Wyslij": {"url": GOOD, "label": "W"}, "Zwykly": {"url": GOOD, "label": "Z"},
       "Evil": {"url": "https://evil.example/x", "label": "E"}, "Name": "server"}
READS = []


def _read_row(tid, rid, ctx, page_id=None, widget_id=None):
    READS.append((tid, rid))
    if int(rid) != 7:
        raise HTTPException(status_code=404, detail="Row not found")
    return dict(ROW)


g.read_row = _read_row
os.environ["N8N_WEBHOOK_SECRET"] = "s3cret"
os.environ["N8N_WEBHOOK_HOSTS"] = "n8n.example.com"
os.environ["N8N_WEBHOOK_TENANTS"] = "t_own"   # T2458


def user(*roles):
    return {"tenant_id": TENANT, "role": roles[0] if roles else None,
            "user": {"roles": list(roles)}, "session": {"login": "t@x"}}


TECH = user("role1")


def fire(body, ctx=TECH):
    CALLS.clear()
    return status_of(lambda: ra.fire_url(body, ctx))


# ── point 1 ──────────────────────────────────────────────────────────────
check("P1 bare {url} (the exploit) refused 400, nothing sent",
      fire({"url": "https://n8n.example.com/webhook/edablo-mail", "method": "POST"}) == 400 and not CALLS)
check("P1 a field that is NOT webhookSilent -> 403, nothing sent",
      fire({"tableId": 1272, "rowId": 7, "fieldId": "field_15682"}) == 403 and not CALLS)
check("P1 foreign/unknown table -> 404, nothing sent",
      fire({"tableId": 99999, "rowId": 7, "fieldId": 15680}) == 404 and not CALLS)
check("P1 role outside the field's editRoles -> 403 (UI lock parity), nothing sent",
      fire({"tableId": 1272, "rowId": 7, "fieldId": 15681}) == 403 and not CALLS)
check("P1 row the caller cannot read -> 404, nothing sent",
      fire({"tableId": 1272, "rowId": 8, "fieldId": 15680}) == 404 and not CALLS)
code = fire({"tableId": "1272", "rowId": "7", "fieldId": "field_15680", "url": "https://evil.example/x"})
check("P1 happy path: URL comes from the CELL (a url in the body is ignored)",
      code == 200 and len(CALLS) == 1 and CALLS[0][1] == GOOD, (code, CALLS))
check("P1 happy path: secret attached, redirects NOT followed",
      CALLS and CALLS[0][2].get("headers", {}).get("X-EDABLO-Secret") == "s3cret"
      and CALLS[0][2].get("allow_redirects") is False, CALLS)
check("P1 role in editRoles may fire the locked field",
      fire({"tableId": 1272, "rowId": 7, "fieldId": 15681}, user("role9")) == 200 and len(CALLS) == 1)
FM["field_15690"] = {"webhookSilent": True}
check("P1 a silent cell pointing off the allowlist -> 400, nothing sent",
      fire({"tableId": 1272, "rowId": 7, "fieldId": 15690}) == 400 and not CALLS)

# ── point 2 ──────────────────────────────────────────────────────────────
PAGE = {"_v": 3, "views": [{"id": "v", "sections": [{"id": "s", "header": {}, "body": {"kind": "composer", "layout": [
    {"id": "w_lock", "type": "data", "config": {}, "shared": {"permissions": {"visibleTo": ["role2"]}},
     "views": [{"viewId": "v1", "type": "table", "typeConfig": {"buttons": [
         {"buttonId": "b1", "label": "x", "action": {"kind": "url", "url": "https://example.com/"}}]}}]}]}}]}]}
ra._load_page = lambda pid, tid=None, namespace=None: PAGE
ra.interface_namespace = lambda ctx, draft: "live"
ra._role_allowed = lambda b, ctx: True
GATE = {}
perms.is_widget_accessible = lambda ctx, pid, wid: GATE.setdefault("ok", True) and GATE["ok"]


def run(ctx=TECH):
    return status_of(lambda: ra.run_action({"pageId": "x_t2405gate", "widgetId": "w_lock", "buttonId": "b1"}, ctx))


GATE["ok"] = False
check("P2 page/widget the role may not open -> 403", run() == 403)
GATE["ok"] = True
check("P2 same button, page/widget open -> 200 (gate does not over-block)", run() == 200)
_src = open(os.path.join(_ROOT, "backend", "router_actions.py"), encoding="utf-8").read()
check("P2 the gate sits before the role check and is skipped only for record layouts",
      _src.index("is_widget_accessible(ctx, page_id, str(widget_id))") < _src.index("if not _role_allowed(button, ctx):")
      and "if not isinstance(rl, dict):\n        from .permissions import is_widget_accessible" in _src)

# ── point 3 ──────────────────────────────────────────────────────────────
CALLS.clear()
ra._post_webhook("https://n8n.example.com/webhook/a", "POST", {}, {"X-EDABLO-Secret": "s"}, 5)
ra._post_webhook("https://n8n.example.com/webhook/a", "GET", {}, {"X-EDABLO-Secret": "s"}, 5)
check("P3 _post_webhook POST and GET: allow_redirects=False",
      len(CALLS) == 2 and all(c[2].get("allow_redirects") is False for c in CALLS), CALLS)
_mail = open(os.path.join(_ROOT, "backend", "mailer.py"), encoding="utf-8").read()
check("P3 mailer (also sends the secret): allow_redirects=False", "allow_redirects=False" in _mail)

# ── point 4 ──────────────────────────────────────────────────────────────
READS.clear()
r = g.server_webhook_context({"tableId": 55555, "rowId": 7, "fields": {"Name": "forged"}}, TECH)
check("P4 a foreign tableId is dropped, and so are rowId/fields", r == {"tableId": None} and not READS, r)
r = g.server_webhook_context({"tableId": 1272, "rowId": 7, "fields": {"Name": "forged"}}, TECH)
check("P4 fields come from the server read, not the client",
      r.get("fields", {}).get("Name") == "server" and r.get("rowId") == 7 and r.get("recordUuid") == "u-7", r)
r = g.server_webhook_context({"tableId": 55555, "rowId": 7}, TECH, record_table_id=938)
check("P4 a record layout's table wins over the client's", r.get("tableId") == 938, r)
check("P4 a row the caller cannot read -> 404 (button refuses, sends nothing)",
      status_of(lambda: g.server_webhook_context({"tableId": 1272, "rowId": 8}, TECH)) == 404)
check("P4 header button context ({tableId} only) keeps working", g.server_webhook_context({"tableId": 1272}, TECH) == {"tableId": 1272})
ra._resolve_table_name = lambda tid: None if tid is None else "name-%s" % tid
p = ra._build_webhook_payload({"buttonId": "b"}, {}, {"tableId": 55555, "fields": {"a": 1}}, TECH, "p", "w")
check("P4 payload: foreign table -> tableId/tableName None, no client fields",
      p["tableId"] is None and p["tableName"] is None and "fields" not in p, p)

# ── point 5 ──────────────────────────────────────────────────────────────
_th = open(os.path.join(_ROOT, "backend", "router_thumbnail.py"), encoding="utf-8").read()
check("P5 thumbnail/preview: no shared-cache header left", "public, max-age" not in _th
      and _th.count('"Cache-Control": _ft.cache_control(exp)') == 2)   # T2615: as long as the link lives
from backend.file_tokens import cache_control  # noqa: E402
check("P5 that header is always private", all(cache_control(x).startswith("private, max-age=") for x in ("", None, 0, 4102444800)))

print("\n%d passed, %d failed" % (len(PASS), len(FAIL)))
sys.exit(1 if FAIL else 0)
