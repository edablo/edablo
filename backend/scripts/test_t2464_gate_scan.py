#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2464 (R2-38): what check_gate_fail_open sees, and the fail-opens it found.

    python3 backend/scripts/test_t2464_gate_scan.py
"""
import fnmatch
import json
import os
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="t2464_")
os.environ["PANEL_DATA_DIR"] = TMP           # before tenant_paths is imported

from backend.scripts.skip_policy import skip_import  # noqa: E402

try:
    from fastapi import HTTPException, Response
    from backend.scripts import check_gate_fail_open as GATE
    from backend import public_demo as PD, router_stat as ST, router_tokens as TK
    from backend import router_rawdata_fields as RF, router_public_links as PL
except Exception as exc:                                  # pragma: no cover
    skip_import("test_t2464_gate_scan", exc)

FAILS = []


def check(name, got, want):
    ok = got == want
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else "  got %r, want %r" % (got, want)))
    if not ok:
        FAILS.append(name)


def status(fn):
    try:
        fn()
    except HTTPException as e:
        return e.status_code
    return "went on"


def kinds(src, name="x.py"):
    return [k for _ln, k, _fn in GATE.hits(src, name)]


print("1. the sample the old check missed: submit_record_form before 81250642c")
PRE_FIX = '''
def submit_record_form(table_id, body, user):
    cfg = {}
    if os.path.exists(path):
        try:
            with open(path, encoding='utf-8') as f:
                cfg = json.load(f)
        except Exception:
            cfg = {}
    cfg = normalize_record_forms(cfg, tid)
'''
check("caught", kinds(PRE_FIX), ["answer"])
check("caught with `pass` instead of the assignment", kinds(PRE_FIX.replace("            cfg = {}\n    cfg", "            pass\n    cfg")), ["default"])
check("router_recordform.py is a gate file",
      any(fnmatch.fnmatch("router_recordform.py", g) for g in GATE.GATES), True)

print("2. the shapes")
T = "def %s(a):\n"
BODY = "    try:\n        rules = load(a)\n    except Exception:\n        %s\n"
check("a default set before the try, then pass", kinds(T % "gate" + "    rules = []\n" + BODY % "pass" + "    return judge(rules)\n"), ["default"])
check("... and when the handler only logs", kinds(T % "gate" + "    rules = {}\n" + BODY % "log('x')" + "    return judge(rules)\n"), ["default"])
check("... a tuple of defaults", kinds(T % "gate" + "    rules, b = None, 1\n" + BODY % "pass" + "    return judge(rules)\n"), ["default"])
check("the LAST write before the try counts", kinds(T % "gate" + "    rules = []\n    rules = [DENY]\n" + BODY % "pass" + "    return judge(rules)\n"), [])
check("pass, then an open return", kinds(T % "gate" + "    try:\n        return load(a)\n    except Exception:\n        pass\n    return True\n"), ["default"])
check("pass, then a refusal", kinds(T % "gate" + "    try:\n        return load(a)\n    except Exception:\n        pass\n    return False\n"), [])
check("the handler refuses", kinds(T % "gate" + "    rules = []\n" + BODY % "refuse_unreadable('x')" + "    return judge(rules)\n"), [])
LOOP = T % "gate" + "    for r in a:\n        try:\n            x = load(r)\n        except Exception:\n            continue\n"
check("continue inside a rule loop", kinds(LOOP), ["continue"])
check("continue for an absent file", kinds(LOOP.replace("Exception", "FileNotFoundError")), [])
for fn in ("is_page_blocked", "nav_page_blocked", "field_hidden", "refuse_x", "is_denied"):
    check("return False in " + fn, kinds(T % fn + BODY % "return False"), ["answer"])
    check("return True in %s refuses" % fn, kinds(T % fn + BODY % "return True"), [])
check("return False in may_open refuses", kinds(T % "may_open" + BODY % "return False"), [])
check("require_* goes on", kinds(T % "_require_x" + BODY % "pass"), ["no-refusal"])
check("a direct widget_op_allowed", kinds("def r(c, w):\n    return widget_op_allowed(c, w, 'allowImport')\n"), ["op-direct"])
check("... under another name", kinds("from .permissions import widget_op_allowed as _w\ndef r(c, w):\n    return _w(c, w, 'allowImport')\n"), ["op-direct"])
check("... not in the helper's own file", kinds("def r(c, w):\n    return widget_op_allowed(c, w, 'x')\n", "permissions.py"), [])

print("3. the list")


def run(source, listed):
    root = tempfile.mkdtemp(prefix="t2464_tree_")
    os.makedirs(os.path.join(root, "backend", "scripts"))
    with open(os.path.join(root, "backend", "deps.py"), "w", encoding="utf-8") as f:
        f.write(source)
    with open(os.path.join(root, "backend", "scripts", GATE.BASELINE), "w", encoding="utf-8") as f:
        f.write(listed)
    return [p for p in GATE.check(root)[0] if not p.startswith("GATES names")]


ONE = T % "gate" + BODY % "return None"
LINE = "1 answer deps.py::gate  # only a label is lost\n"
check("not listed: fails", bool(run(ONE, "")), True)
check("listed with a reason: passes", run(ONE, LINE), [])
check("a second one in the same function fails", bool(run(ONE + BODY % "return []", LINE)), True)
check("the same in another function fails", bool(run(ONE + ONE.replace("gate", "other"), LINE)), True)
check("a line the code no longer needs fails", bool(run("x = 1\n", LINE)), True)
check("no reason: fails", bool(run(ONE, "1 answer deps.py::gate\n")), True)
check("listed twice: fails", bool(run(ONE, LINE + LINE)), True)
check("this tree", GATE.check(ROOT)[0], [])


print("4. what the wider scan found")


def put_demo(tenant, text):
    os.makedirs(os.path.join(TMP, tenant), exist_ok=True)
    with open(os.path.join(TMP, tenant, PD.FILE), "w", encoding="utf-8") as f:
        f.write(text)


put_demo("demo-torn", "{not json")
put_demo("demo-ok", json.dumps({"login": "d@x.y", "password": "p"}))
torn = {"tenant_id": "demo-torn", "session": {"login": "d@x.y"}}
check("demo switch unreadable: nothing goes out", status(lambda: PD.refuse_outbound(torn)), 403)
check("... no mail", PD.mail_blocked("demo-torn"), True)
check("... small uploads", PD.upload_cap("demo-torn", 10 ** 9), PD.UPLOAD_MAX_BYTES)
check("... the shared account stays as it is", status(lambda: PD.refuse_for_demo_account(torn, "x")), 403)
check("... but the sign-in brake stays on", PD.is_demo_login("demo-torn", "d@x.y"), False)
check("... and no sign-in is printed", PD.config("demo-torn"), None)
check("no switch file: an ordinary tenant", (PD.is_public("demo-none"), status(lambda: PD.refuse_outbound({"tenant_id": "demo-none"}))), (False, "went on"))


def boom(*_a, **_k):
    raise RuntimeError("the database is away")


ST._get_meta = boom
check("stat by field TITLE, schema unreadable: refused", status(lambda: ST._stat_field_blocked({}, "5", "Salary")), 503)

calls = []
TK._require_owner = lambda c: "t"
TK._registry_get = lambda t, r: {"name": "n8n", "baserow_token_id": 9, "workspace_id": 1}
TK.tenant_workspace_id = lambda t: 1
TK._all_tables_flag = lambda t, r: False
TK._revoke_baserow = lambda b: calls.append("revoked")
TK._registry_delete = lambda t, r: calls.append("deleted")
TK._mint = lambda *a, **k: calls.append(("minted", k.get("scopes"))) or {"baserow_token_id": 10}
TK.audit.log_change = lambda *a, **k: None
TK.baserow_identity.get_token_permissions = lambda b: {"read": True, "update": True}
TK.baserow_identity.get_token_scopes = boom
check("regenerate, table limits unreadable: refused", status(lambda: TK.regenerate_token(3, Response(), current={})), 503)
check("... and the old key still stands", calls, [])
TK.baserow_identity.get_token_scopes = lambda b: {"read": [7]}
TK.regenerate_token(3, Response(), current={})
check("regenerate otherwise keeps the limits", calls, ["revoked", "deleted", ("minted", {"read": [7]})])


def br_down(*_a, **_k):
    raise HTTPException(502, "Baserow is away")


RF._br_j = br_down
RF.require_field_in_tenant = lambda *a: None
check("field through a link that will not read: refused",
      status(lambda: RF._clean_field_body({"name": "x", "through_field_id": 5}, {"tenant_id": "t"})), 502)


import auth as AU  # noqa: E402
AU._REVOKED_FILE = os.path.join(TMP, "revoked.json")
AU.REVOKED = {"k": 10 ** 10}
with open(AU._REVOKED_FILE, "w", encoding="utf-8") as f:
    f.write('{"k": 1')
check("a torn sign-out file: what this process knows stays", AU._read_revoked(), {"k": 10 ** 10})
os.remove(AU._REVOKED_FILE)
check("no sign-out file: nobody is signed out", AU._read_revoked(), {})


class Cur:
    def __init__(self, row):
        self.row = row

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, *a):
        pass

    def fetchall(self):
        return [self.row]

    def cursor(self):
        return self

    def close(self):
        pass


def links(ef, cf):
    row = (1, "tok", None, ef, cf, "l", None, False, None, None, 0, "a", None, None, None, False, False, {}, None, None)
    PL.pg_connect = lambda **k: Cur(row)
    return len(PL.list_public_links(tableId=5, rowId=None, mode="create", current={"tenant_id": "t"})["links"])


PL._ensure_table = lambda: None
PL._require_link_table = PL._require_panel_link_right = lambda *a: None
PL._link_unrestricted = lambda c: False
PL._link_url = lambda t, k: "u"
PL._role_field_names = lambda c, t: ({"Salary"}, set())
import backend.row_scope as RS  # noqa: E402
RS.row_scope_ids = lambda *a, **k: None
check("link list: readable fields are listed", links('["Name"]', '["Name"]'), 1)
check("link list: a hidden context field is not", links('["Name"]', '["Salary"]'), 0)
check("link list: context fields that will not read are not", links('["Name"]', '["Sal'), 0)
check("link list: editable fields that will not read are not", links('["Na', '["Name"]'), 0)

print("\ntest_t2464_gate_scan: %d failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
