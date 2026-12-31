#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2733 -- the Button field of Baserow 3.

  1. a field without a column never reaches a caller that builds SELECT from the catalogue;
  2. the address of "Open URL" is worked out here, only for web/mail/phone links;
  3. who may press: tenant, hidden field, "Who can edit", record not visible -> refused
     BEFORE Baserow is asked;
  4. Baserow's answers: done, job, failed job, still running, refusals;
  5. the person's session: derived password, never set on an account that is not ours.

    python3 backend/scripts/test_native_button.py
"""
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from backend.scripts.skip_policy import skip_import  # noqa: E402

try:
    from fastapi import HTTPException
    import backend.action_webhook_guard as g
    import backend.baserow_admin as ba
    import backend.baserow_client as bc
    import backend.baserow_identity as ident
    import backend.baserow_person as person
    import backend.button_address as addr
    import backend.native_button as nb
    import backend.permissions_fields as pf
    import backend.pg as pgmod
    import backend.public_demo as demo
    import backend.schema_lookup as sl
    import backend.tenant_context as tc
except Exception as exc:                                  # pragma: no cover
    skip_import("test_native_button", exc)

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS  " if cond else "FAIL  ") + name + ("" if cond else "  " + str(detail)))


def refused(fn):
    try:
        out = fn()
    except HTTPException as e:
        return e.status_code, e.detail
    return 200, out


# ── 1. catalogue ─────────────────────────────────────────────────────────
class _Cur:
    rows = [(1, "Name", "textfield", True), (2, "Send", "buttonfield", False), (3, "Price", "numberfield", False)]

    def execute(self, *a):
        pass

    def fetchall(self):
        return self.rows


check("catalogue leaves the button out", [r[0] for r in sl.field_catalog(_Cur(), 5)] == [1, 3])
check("with primary: the same", [r[0] for r in sl.field_catalog_with_primary(_Cur(), 5)] == [1, 3])
check("every=True names it", [r[0] for r in sl.field_catalog(_Cur(), 5, every=True)] == [1, 2, 3])

# ── 2. address ───────────────────────────────────────────────────────────
REC = {"id": 7, "field_1": "Ala & Ola", "field_3": 12.0, "field_4": None, "field_5": [{"value": "A"}, {"value": "B"}]}
RES = {"11": {"data": {"field_9": "x9", "body": {"a": [5, 6]}}, "field_names": {"New": "field_9"}}}


def url(formula, rec=REC):
    return addr.address(addr.parse({"formula": formula, "mode": "simple"}), rec, RES)


def fails(formula, kind):
    try:
        url(formula)
    except kind:
        return True
    return False


_asked = []
_fs = [{"id": "field_7", "base_uidt": "Button"}, {"id": "field_8", "base_uidt": "Formula", "uidt": "Button"}]
nb.add_button_info(type("C", (), {"execute": lambda s, q, a: _asked.extend(a[0]), "fetchall": lambda s: [(7, "Go", True, False)]})(), _fs)
check("schema: the label rides on the field of Baserow, not on a formula", (_asked, _fs[0]["button"], "button" in _fs[1]) == ([7], {"label": "Go", "hasActions": True, "opensNewTab": False}, False))
_asked.clear(); nb.add_button_info(None, [_fs[1]])
check("schema: a table without such a field asks nothing (Baserow 2 has no such tables)", _asked == [])
check("plain text", url("'https://a.pl/x'") == "https://a.pl/x")
check("raw mode", addr.parse({"formula": "https://a.pl", "mode": "raw"}) == ("text", "https://a.pl"))
check("concat + get + encode", url("concat('https://a.pl/?q=', encode_uri_component(get('fields.field_1')), '&id=', get('fields.id'))")
      == "https://a.pl/?q=Ala%20%26%20Ola&id=7")
check("whole number without .0", url("concat('https://a.pl/', get('fields.field_3'))") == "https://a.pl/12")
check("empty cell is empty", url("concat('https://a.pl/', get('fields.field_4'), 'z')") == "https://a.pl/z")
check("list of links", url("concat('https://a.pl/', get('fields.field_5'))") == "https://a.pl/A,%20B")
check("earlier action, by name and deep", url("concat('https://a.pl/', get('previous_action.11.New'), get('previous_action.11.body.a.1'))")
      == "https://a.pl/x96")
check("escaped quote", url(r"concat('https://a.pl/', 'it\'s')") == "https://a.pl/it's")
check("no scheme gets https", url("'www.a.pl/x'") == "https://www.a.pl/x")
check("mailto", url("'mailto:a@example.org'") == "mailto:a@example.org")
for bad in ("'javascript:alert(1)'", "'java\\tscript:alert(1)'", "'data:text/html,x'", "''", "'/local'", "concat('', get('fields.field_4'))"):
    check("no address: " + bad, fails(bad, addr.NoValue))
check("unknown field has no value", fails("concat('https://a.pl/', get('fields.field_99'))", addr.NoValue))
for bad in ("if(true, 'a', 'b')", "'a' + 'b'", "get('user.email')", "concat('a'", "now()"):
    check("unsupported: " + bad, fails(bad, addr.Unsupported))

# ── 3. who may press ─────────────────────────────────────────────────────
SENT = []
ANSWER = {}
CATALOG = [(1, "Name", "textfield"), (2, "Send", "buttonfield"), (4, "Secret", "buttonfield"), (6, "Locked", "buttonfield")]
ACTIONS = [{"id": 10, "type": "http_request"}]


class _Conn:
    def cursor(self):
        return None

    def close(self):
        pass


def _tenant(tid, tenant):
    if int(tid) != 5:
        raise HTTPException(status_code=404, detail="Table not found")


def _read_row(tid, rid, ctx, page=None, widget=None):
    if int(rid) != 7:
        raise HTTPException(status_code=404, detail="Row not found")
    return {}


def _as_person(ctx, method, path, body=None, timeout=60):
    SENT.append((method, path, body))
    if path.startswith("/api/jobs/"):
        return 200, ANSWER["jobs"].pop(0) if len(ANSWER["jobs"]) > 1 else ANSWER["jobs"][0]
    return ANSWER["press"]


pgmod.pg_connect = lambda *a, **k: _Conn()
sl.field_catalog = lambda cur, tid, every=False: [c for c in CATALOG if every or c[2] not in sl.NO_DATA_MODELS]
tc.require_table_in_tenant = _tenant
demo.refuse_outbound = lambda ctx: None
g.read_row = _read_row
pf.blocked_cols_for_request = lambda ctx, tid: {"field_4"}
pf.edit_blocked_cols_for_request = lambda ctx, tid: {"field_6"}
ba._br_j = lambda path, *a, **k: ACTIONS
_real_as_person = person.as_person
person.as_person = _as_person
nb._record = lambda ctx, tid, rid, cat: {"id": rid, "field_1": "Ala"}
nb.time.sleep = lambda s: None
CTX = {"tenant_id": "t", "session": {"login": "a@x"}}


def press(field=2, row=7, table=5):
    SENT.clear()
    return refused(lambda: nb.press_field({"tableId": table, "rowId": row, "fieldId": field}, CTX))


ANSWER["press"] = (200, {"results": [], "client_actions": []})
check("a press goes through", press() == (200, {"ok": True, "open": []}) and SENT[0][2] == {"row_id": 7}, SENT)
for label, kw, code in (("foreign table", {"table": 9}, 404), ("hidden field", {"field": 4}, 404), ("ordinary field", {"field": 1}, 404),
                        ("locked for the role", {"field": 6}, 403), ("record not visible", {"row": 8}, 404), ("no id", {"row": "x"}, 400)):
    got = press(**kw)
    check("refused, Baserow not asked: " + label, got[0] == code and not SENT, (got, SENT))

ACTIONS[:] = []
check("no actions", press()[0] == 409 and not SENT)
ACTIONS[:] = [{"id": 12, "type": "open_url", "url": {"formula": "if(true,'a','b')", "mode": "simple"}, "target": "blank"}]
check("an address we cannot work out stops the press before it runs", press()[0] == 422 and not SENT)

# ── 4. answers ───────────────────────────────────────────────────────────
OPEN = {"id": 12, "type": "open_url", "target": "blank",
        "url": {"formula": "concat('https://a.pl/', get('fields.field_1'))", "mode": "simple"}}
ACTIONS[:] = [OPEN]
ANSWER["press"] = (200, {"results": [], "client_actions": [OPEN]})
check("address to open", press()[1] == {"ok": True, "open": [{"url": "https://a.pl/Ala", "newTab": True}]})
ACTIONS[:] = [{"id": 10, "type": "http_request"}]
ANSWER["press"] = (202, {"id": 44})
ANSWER["jobs"] = [{"state": "pending"}, {"state": "finished", "results": [{"secret": 1}], "client_actions": []}]
check("job: waits, and Baserow's results stay on the server", press() == (200, {"ok": True, "open": []}) and SENT[-1][1] == "/api/jobs/44/")
ANSWER["jobs"] = [{"state": "failed", "human_readable_error": "The endpoint said no"}]
check("failed job says why", press() == (422, "The endpoint said no"))
ANSWER["jobs"] = [{"state": "started"}]
nb.WAIT_S = 0.05
nb.time.sleep = __import__("time").sleep
check("long job: still running", press()[1] == {"ok": True, "running": True, "open": []})
for code, body, want in ((400, {"error": "ERROR_WORKFLOW_ACTION_DISPATCH_FAILED", "detail": "Row is gone"}, 422),
                         (400, {"error": "ERROR_MAX_JOB_COUNT_EXCEEDED"}, 429), (400, {"error": "ERROR_USER_NOT_IN_GROUP"}, 403),
                         (409, {}, 409), (404, {}, 404), (403, {}, 403), (500, {}, 502)):
    ANSWER["press"] = (code, body)
    check("Baserow %d %s -> %d" % (code, body.get("error", ""), want), press()[0] == want)

# ── 5. session ───────────────────────────────────────────────────────────
person.as_person = _real_as_person
os.environ["BASEROW_TOKEN_KEY"] = "k" * 44
STATE = {"pw": None, "set": 0, "adopt": True, "logins": 0}


def _pub(method, path, body=None, jwt=None, token=None):
    STATE["logins"] += 1
    return (200, {"access_token": "J%d" % STATE["logins"]}) if body["password"] == STATE["pw"] else (401, "no")


def _set(uid, pw):
    STATE["pw"], STATE["set"] = pw, STATE["set"] + 1


ident._pub, ident._set_password = _pub, _set
ident.has_token = lambda t, l: True
ident.baserow_user_id = lambda t, l: 31
ident._email_of = lambda uid: "p@x"
ident.tenant_workspace_id = lambda t: 9
ident._may_adopt = lambda uid, ws: STATE["adopt"]
bc._acting_login = lambda ctx: ctx["session"]["login"]
ba.BASEROW_ADMIN_EMAIL = "admin@x"

person._SESSIONS.clear()
STATE["adopt"] = False
check("an account that is not ours is left alone", refused(lambda: person.session_of(CTX))[0] == 409 and STATE["set"] == 0)
STATE["adopt"] = True
first = person.session_of(CTX)
check("first press sets the password once", first and STATE["set"] == 1)
check("then the session is kept", person.session_of(CTX) == first)
person._SESSIONS.clear()
person.session_of(CTX)
check("another process signs in with the same password", STATE["set"] == 1)
check("another account, another password", person._password(31) != person._password(32))
CALLS = []


def _send(jwt, method, path, body, timeout):
    CALLS.append(jwt)
    return (401, {}) if len(CALLS) == 1 else (200, {"ok": 1})


person._send = _send
check("an expired session is renewed once", person.as_person(CTX, "GET", "/x") == (200, {"ok": 1}) and CALLS[0] != CALLS[1], CALLS)
ident._pub = lambda *a, **k: (-1, "timeout")
person._SESSIONS.clear()
check("Baserow down: 503, no password change", refused(lambda: person.session_of(CTX))[0] == 503 and STATE["set"] == 1)

print("\n%d passed, %d failed" % (len(PASS), len(FAIL)))
sys.exit(1 if FAIL else 0)
