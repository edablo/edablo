#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_pat_scope_matrix.py -- T2072: token SCOPE x ROUTE, as a test.
#
# The ticket's matrix "zakres x trasa", written down where it cannot drift:
#
#   A. every route a designer token adds is REFUSED to a data token (403) and
#      ACCEPTED for a designer token -- through pat_principal_or_none, not just
#      path_allowed, so the order of the checks is under test too;
#   B. every designer route is TRACEABLE to one of four reasons: a Proposal build
#      op (proposal.ALLOWED_OPS), the inverse of one (proposal.NEVER_ALLOWED says
#      "only ever the INVERSE"), a before-state read, or the AI-builder API. A
#      route that is none of those is a widening nobody decided;
#   C. every designer route EXISTS in the app's routing table (a rotted entry
#      reads like a working one -- the T1754 lesson);
#   D. every route in router_ai_builder.py CALLS the gate (_require) -- the
#      check_row_scope_coverage pattern: the CALL, not the import. With a
#      negative control on a synthetic router, so the checker is proven to bite;
#   E. a designer token whose account lost the designer role is refused live.
#
#   python3 backend/scripts/test_pat_scope_matrix.py
import ast
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

from fastapi import HTTPException  # noqa: E402

from backend import personal_tokens as pt  # noqa: E402
from backend.proposal import ALLOWED_OPS, BUILD_KINDS, HIGH_RISK_KINDS, NEVER_ALLOWED  # noqa: E402
from backend.scripts.skip_policy import skip_import  # noqa: E402

FAILS = []


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        FAILS.append(name)


def sample(rx):
    """A concrete path a pattern accepts: \\d+ -> 12, page id -> x_t2072, prp id."""
    s = rx.replace(pt._PAGE, "x_t2072")
    s = s.replace("prp_[0-9a-f]{12}", "prp_0123456789ab")
    s = s.replace(r"\d+", "12")
    return s


def template_rx(path):
    """FastAPI template -> the same regex dialect as the allowlist."""
    return re.sub(r"\{(table_id|field_id|row_id)\}", r"\\d+",
                  path.replace("{page_id}", pt._PAGE))


# ── A. scope x route through the real resolver ───────────────────────────────
TID = "a1b2c3d4e5f6"
SECRET = "S" * 43
TOKEN = f"{pt.PREFIX}{TID}_{SECRET}"
STATE = {}


class _URL:
    def __init__(self, path):
        self.path = path


class Req:
    def __init__(self, method, path):
        self.headers = {"host": "panel.example.com", "authorization": f"Bearer {TOKEN}"}
        self.method = method
        self.url = _URL(path)
        self.client = None


def status_of(fn):
    try:
        fn()
    except HTTPException as exc:
        return exc.status_code
    return 200


pt._lookup_row = lambda tid: STATE["row"] if tid == TID else None
pt._host_tenant = lambda host: None
pt._tenant_active = lambda t: True
pt._user_snapshot = lambda login, t: STATE["user"]
pt._touch = lambda tid: None
pt._client_ip = lambda r: "203.0.113.7"
pt._ensure_scope_column = lambda: None

import backend.tenant_settings as _ts  # noqa: E402
_ts.can_edit_schema = lambda cur: bool(STATE.get("designer"))


def as_scope(scope, designer=True):
    STATE.clear()
    STATE.update(row=("northwind", "jan@example.com", pt._sha(SECRET), None, False, scope),
                 user={"active": True, "role": "owner", "roles": ["owner"], "name": "E",
                       "designer": designer},
                 designer=designer)
    pt._fails.clear()


print("[A] scope x route")
for method, rx in pt._ALLOW_DESIGNER:
    path = sample(rx)
    as_scope("data")
    got_data = status_of(lambda: pt.pat_principal_or_none(Req(method, path)))
    as_scope("designer")
    got_des = status_of(lambda: pt.pat_principal_or_none(Req(method, path)))
    check(f"{method} {path}: data token 403, designer token 200 (got {got_data}/{got_des})",
          got_data == 403 and got_des == 200)
as_scope("designer")
check("designer token keeps the data routes",
      status_of(lambda: pt.pat_principal_or_none(Req("GET", "/api/baserow/tables/12/data"))) == 200)
for method, path in (("POST", "/api/interface/publish"), ("GET", "/api/customers"),
                     ("POST", "/api/tokens"), ("POST", "/api/automations"),
                     # T2100: a token never lists or revokes tokens
                     ("GET", "/api/personal-tokens"),
                     ("DELETE", "/api/personal-tokens/abc123def456"),
                     ("POST", "/api/raw/tables/12/fields/12/duplicate"),
                     # T2315: bulk-create/patch/delete are data routes now; the
                     # batch DUPLICATE stays off every scope
                     ("POST", "/api/baserow/tables/12/rows/bulk-duplicate")):
    as_scope("designer")
    check(f"designer token refused on {method} {path}",
          status_of(lambda: pt.pat_principal_or_none(Req(method, path))) == 403)
# T2585: comments. A data token reads, prepares and sends; the panel's own writes are off every scope.
for method, path in (("GET", "/api/comments"), ("POST", "/api/comments/preview"), ("POST", "/api/comments/send")):
    for scope, want in (("data", 200), ("designer", 200), ("backup", 403)):
        as_scope(scope)
        check(f"comments: {method} {path} with a {scope} token -> {want}",
              status_of(lambda: pt.pat_principal_or_none(Req(method, path))) == want)
for method, path in (("POST", "/api/comments"), ("PATCH", "/api/comments/12"), ("DELETE", "/api/comments/12"), ("POST", "/api/comments/12/resolve"),
                     ("GET", "/api/comments/stream"), ("GET", "/api/comments/preview"), ("POST", "/api/comments/preview/x")):
    for scope in pt.SCOPES:
        as_scope(scope)
        check(f"comments: {method} {path} is off a {scope} token",
              status_of(lambda: pt.pat_principal_or_none(Req(method, path))) == 403)
as_scope("bogus-scope")
check("an unknown scope reads as data",
      status_of(lambda: pt.pat_principal_or_none(Req("POST", "/api/raw/tables"))) == 403)

print("[E] designer token needs the role LIVE")
as_scope("designer", designer=False)
check("designer token of a demoted account -> 403",
      status_of(lambda: pt.pat_principal_or_none(Req("POST", "/api/raw/tables"))) == 403)
# The WHOLE token stops, data routes included: a designer token is a builder's
# credential, and a person who is no longer a builder holds a data token if
# they need one. Narrower than "keep what a data token could do" on purpose.
check("...on its data routes too",
      status_of(lambda: pt.pat_principal_or_none(Req("GET", "/api/baserow/tables/12/data"))) == 403)

# ── B. traceability ─────────────────────────────────────────────────────────
print("[B] every designer route has a reason")
op_routes = {(m, template_rx(p)) for k in BUILD_KINDS + ("page.save",)
             for m, p in ALLOWED_OPS[k] if not p.endswith("/duplicate")}
inverse_routes = {(m, template_rx(p)) for m, p, _why in NEVER_ALLOWED if m == "DELETE"
                  and ("/api/raw/" in p or "unlinked-pages" in p)}
# T2113: field.delete / table.delete are OPS now, but panel-only ops (HIGH_RISK_KINDS,
# never from a token: router_ai_builder 403s the apply). For a TOKEN their DELETE
# routes remain what they were -- the conditional inverse of a create, guarded by
# pat_inverse_guard -- so they count as "inverse" here, never as "op".
inverse_routes |= {(m, template_rx(p)) for k in HIGH_RISK_KINDS for m, p in ALLOWED_OPS[k] if m == "DELETE"}
# T2227: an OWNER's connector (both tenant switches on) runs the high-risk ops and
# their trash-restore undo -- every one of those routes is on the designer list,
# held by pat_inverse_guard to the locked proposal (test_pat_inverse_guard [H]),
# and NONE is on the data list.
high_risk_routes = {(m, template_rx(p)) for k in HIGH_RISK_KINDS for m, p in ALLOWED_OPS[k]}
inverse_routes |= {("POST", r"/api/raw/tables/\d+/fields/\d+/restore"), ("POST", r"/api/raw/tables/\d+/restore")}
for m, p in sorted(high_risk_routes | {("POST", r"/api/raw/tables/\d+/fields/\d+/restore"),
                                       ("POST", r"/api/raw/tables/\d+/restore")}):
    check(f"T2227: high-risk route {m} {p} is reachable by a designer token, never by data",
          pt.path_allowed(m, sample(p), "designer") and not pt.path_allowed(m, sample(p), "data"))
READS = {
    ("GET", r"/api/raw/tables"), ("GET", r"/api/raw/tables/\d+/schema"),
    ("GET", r"/api/raw/tables/\d+/fields/\d+"),
    ("GET", r"/api/raw/tables/\d+/fields/\d+/distinct-values"),
    ("GET", r"/api/raw/tables/\d+/fields/\d+/usage"),
    ("GET", r"/api/page-config/" + pt._PAGE), ("GET", r"/api/sidebar/config"),
    ("GET", r"/api/record-layouts/\d+"), ("GET", r"/api/record-forms/\d+"),
    ("GET", r"/api/table-access"),   # T2562: owner-only route, read by the undo
}
for entry in pt._ALLOW_DESIGNER:
    reason = ("op" if entry in op_routes else "inverse" if entry in inverse_routes
              else "high-risk op" if entry in high_risk_routes
              else "read" if entry in READS
              else "api" if entry[1].startswith(("/api/builder/", "/api/ai-builder/")) else None)
    check(f"{entry[0]} {entry[1]} -> {reason}", reason is not None)
for entry in sorted(op_routes):
    check(f"build op route reachable by designer: {entry[0]} {entry[1]}",
          entry in set(pt._ALLOW_DESIGNER) and not pt.path_allowed(entry[0], sample(entry[1]), "data"))
check("the duplicate route of page.create stays OFF the token (connector never duplicates)",
      not pt.path_allowed("POST", "/api/page-config/x/duplicate", "designer"))

# ── C. every entry is a real route ──────────────────────────────────────────
print("[C] every designer route exists")
try:
    from backend.main import app
except Exception as e:  # pragma: no cover
    skip_import("test_pat_scope_matrix", e)
routes = [(getattr(r, "methods", None) or set(), r.path_regex) for r in app.routes if hasattr(r, "path_regex")]
for method, rx in pt._ALLOW_DESIGNER + tuple(e for e in pt._ALLOW if "/api/comments" in e[1]):
    path = sample(rx)
    check(f"route exists: {method} {path}",
          any(method in ms and prx.match(path) for ms, prx in routes))
# T2107: /api/ai-builder/assistant is the IN-PANEL assistant -- its model runs on
# the server's API key, so a token reaching it would spend our money on the
# customer's behalf. The connector brings its own model; it gets the tools, never
# the chat. Cookie only, asserted for EVERY scope rather than left to the allowlist.
ASSIST = "/api/ai-builder/assistant"
aib = [r for r in app.routes if getattr(r, "path", "").startswith("/api/ai-builder")
       and not r.path.startswith(ASSIST)]
check("router_ai_builder is registered", len(aib) >= 8)
# T2476 (R2-43): the approval of a high-risk proposal is the step a PERSON takes outside
# the assistant's channel -- no token scope may reach it, whatever the route itself says.
APPROVE = "/api/ai-builder/proposals/{pid}/approve"
check("the approve route is registered (T2476)", any(r.path == APPROVE for r in aib))
# T2519: taking a part out of a package is a reviewer's click on the proposal's page.
DROP = "/api/ai-builder/proposals/{pid}/drop"
check("the drop route is registered (T2519)", any(r.path == DROP for r in aib))
for r in aib:
    for m in r.methods:
        path = (r.path.replace("{pid}", "prp_0123456789ab"))
        if r.path in (APPROVE, DROP):
            check(f"NO token scope reaches the approval: {m} {r.path}",
                  not any(pt.path_allowed(m, path, sc) for sc in pt.SCOPES)
                  and not pt.path_allowed_any(m, path))
            continue
        check(f"connector can reach {m} {r.path}", pt.path_allowed(m, path, "designer"))
assist = [r for r in app.routes if getattr(r, "path", "").startswith(ASSIST)]
check("router_ai_chat is registered (T2107)", len(assist) >= 5)
for r in assist:
    for m in r.methods:
        path = r.path.replace("{thread_id}", "thr_0123456789ab")
        check(f"NO token scope reaches the assistant: {m} {r.path}",
              not any(pt.path_allowed(m, path, sc) for sc in pt.SCOPES)
              and not pt.path_allowed_any(m, path))

# ── D. the gate is CALLED in every route ────────────────────────────────────
print("[D] gate call coverage")


def ungated(source, gate="_require", also=()):
    """Route functions (decorated @router.<verb>) that never call `gate` (or one of
    `also` -- a named gate that itself must be shown to call `gate`)."""
    out = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        is_route = any(isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute)
                       and isinstance(d.func.value, ast.Name) and d.func.value.id == "router"
                       for d in node.decorator_list)
        if not is_route:
            continue
        calls = {c.func.id for c in ast.walk(node)
                 if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)}
        if gate not in calls and not (calls & set(also)):
            out.append(node.name)
    return out


def calls_of(source, fname):
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.FunctionDef) and node.name == fname:
            return {c.func.id for c in ast.walk(node) if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)}
    return set()


with open(os.path.join(ROOT, "backend", "router_ai_builder.py"), encoding="utf-8") as f:
    src = f.read()
# T2135: _require_row is _require plus ONE exception (a non-designer's own data-only
# assistant proposal); it counts as the gate only while it still ends in _require.
check("_require_row falls back to _require (T2135)", "_require" in calls_of(src, "_require_row"))
missing = ungated(src, also=("_require_row",))
check("every /api/ai-builder route calls _require or _require_row (%s)" % (missing or "all"), not missing)
with open(os.path.join(ROOT, "backend", "router_ai_package.py"), encoding="utf-8") as f:   # T2519
    pkg_missing = ungated(f.read(), also=("_require_row",))
check("every route of router_ai_package calls the gate (%s)" % (pkg_missing or "all"), not pkg_missing)
with open(os.path.join(ROOT, "backend", "router_ai_access.py"), encoding="utf-8") as f:   # T2562
    acc_src = f.read()
check("the access report asks for a builder AND for the owner", not ungated(acc_src) and not ungated(acc_src, "require_owner"))
with open(os.path.join(ROOT, "backend", "router_ai_chat.py"), encoding="utf-8") as f:
    chat_src = f.read()
chat_missing = sorted(set(ungated(chat_src, "_gate")) & set(ungated(chat_src, "_require_role"))
                      & set(ungated(chat_src, "ai_allowed")))
check("every assistant route runs its role gate (%s)" % (chat_missing or "all"), not chat_missing)
neg = ('@router.get("/x")\ndef a(current=None):\n    _require(current)\n'
       '@router.post("/y")\ndef b(current=None):\n    return 1\n'
       '@router.get("/z")\ndef c(current=None):\n    import _require\n    return 2\n')
check("negative control: a route without the gate CALL is caught (import is not a call)",
      ungated(neg) == ["b", "c"])

print()
if FAILS:
    print(f"{len(FAILS)} FAILED")
    sys.exit(1)
print("all passed")
