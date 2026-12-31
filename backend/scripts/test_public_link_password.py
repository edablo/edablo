#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2733 -- a password on a public link.

  A. (no database) every public route refuses without the note; the note belongs to one
     link and one password; wrong passwords are counted; old links work as before.
  B. (real Postgres, EDABLO_TEST_PG_DSN) made, listed, changed and removed in the table;
     the hash never leaves the server.

    python3 backend/scripts/test_public_link_password.py
"""
import os
import sys
import time
from types import SimpleNamespace as NS

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.environ.setdefault("BASEROW_URL", "http://localhost")
os.environ["FILE_TOKEN_KEY"] = "test-key"

from backend.scripts.skip_policy import skip_import     # noqa: E402

try:
    from fastapi import HTTPException
    from backend import public_form_guard as G
    from backend import public_form_mint as M
    from backend import public_link_password as P
    from backend import router_public_form as R
    from backend import router_public_links as L
    from backend import router_public_upload as U
except Exception as exc:                                 # pragma: no cover
    skip_import("test_public_link_password", exc)

PASS, FAIL = [], []


def check(name, got, want=True):
    (PASS if got == want else FAIL).append(name)
    print(("PASS  " if got == want else "FAIL  ") + name + ("" if got == want else "  got %r want %r" % (got, want)))


def ask(fn, *a, **kw):
    try:
        return 200, fn(*a, **kw)
    except HTTPException as e:
        return e.status_code, e.detail


def req(note=None, ip="203.0.113.5"):
    return NS(headers={P.HEADER: note} if note else {}, cookies={}, client=NS(host=ip))


HASH = P.clean("wiosna 2027")
OTHER = P.clean("zima 2027")
BASE = {"tenant_id": "t", "table_id": 10, "mode": "create", "created_by": "a@x", "prefill": {}, "editable_fields": ["Title"],
        "context_fields": [], "form_id": None, "label": "L", "max_per_day": None, "require_login": False}
LINKS = {"1": {**BASE, "id": 1, "password_hash": HASH}, "2": {**BASE, "id": 2, "password_hash": HASH},
         "3": {**BASE, "id": 3, "password_hash": None}}
R._rate_limit = U._rate_limit = lambda request: None
R._load_link = U._load_link = lambda token: LINKS.get(token)
R._guard_public = U._guard_public = lambda link, request: None
P.ip_key = lambda request: request.client.host
R._RL_CHALLENGE = NS(require=lambda key: None)
R.ip_key = lambda request: "x"
NEED = (401, {"passwordRequired": True})
SPENT = []
G.spend = lambda link, body: SPENT.append(link["id"]) or (_ for _ in ()).throw(HTTPException(418, "past the gate"))
R._fields_for = lambda tid: (_ for _ in ()).throw(HTTPException(418))

# ── the text ─────────────────────────────────────────────────────────────
check("no password stays no password", [P.clean(None), P.clean("")], [None, None])
check("too short", ask(P.clean, "abc  ")[0], 400)
check("not a text", ask(P.clean, 123456)[0], 400)
check("longer than bcrypt reads", ask(P.clean, "ą" * 40)[0], 400)
check("the password is not in the hash", "wiosna" in HASH, False)

# ── the routes ───────────────────────────────────────────────────────────
import asyncio                                           # noqa: E402
import inspect                                           # noqa: E402


def upload(note=None):
    fn = U.upload_for_public_form
    names = inspect.signature(fn).parameters
    kw = {k: v for k, v in {"token": "1", "request": req(note), "file": None, "field": "Title"}.items() if k in names}
    out = fn(**kw)
    return asyncio.run(out) if inspect.iscoroutine(out) else out


check("read: asks for the password", ask(R.get_public_form, "1", req()), NEED)
check("challenge: asks", ask(R.new_challenge, "1", req()), NEED)
check("send: asks, and spends no challenge", (ask(R.submit_public_form, "1", req(), {"values": {"Title": "x"}}), SPENT), (NEED, []))
check("upload: asks", ask(upload), NEED)
check("a link without a password: as before", ask(R.new_challenge, "3", req())[0], 200)
check("...and unlocking it gives an empty note", ask(P.unlock_public_form, "3", req(), {"password": "x"}), (200, {"unlock": ""}))

check("wrong password", ask(P.unlock_public_form, "1", req(), {"password": "wiosna 2026"}), (403, {"wrongPassword": True}))
for bad in (None, "", 5, "x" * 500):
    check("wrong password %r" % (str(bad)[:5],), ask(P.unlock_public_form, "1", req(ip="203.0.113.77"), {"password": bad})[0], 403)
code, out = ask(P.unlock_public_form, "1", req(), {"password": " wiosna 2027 "})
note = out["unlock"]
check("right password", code, 200)
check("the note opens the form", ask(R.get_public_form, "1", req(note))[0] != 401)
check("...the challenge", ask(R.new_challenge, "1", req(note))[0], 200)
check("...the send", ask(R.submit_public_form, "1", req(note), {"values": {"Title": "x"}})[0], 418)
check("another link with the same password: not opened by it", ask(R.new_challenge, "2", req(note)), NEED)
until, mac = note.split(".")
for label, forged in (("longer life", "%d.%s" % (int(until) + 9, mac)), ("no signature", until + "."), ("junk", "ż.ż"), ("just text", "abc")):
    check("forged note: " + label, ask(R.new_challenge, "1", req(forged)), NEED)
old = str(int(time.time()) - 5)
check("an old note", ask(R.new_challenge, "1", req("%s.%s" % (old, P._sign(LINKS["1"], old)))), NEED)
LINKS["1"]["password_hash"] = OTHER
check("changed password: the old note ends", ask(R.new_challenge, "1", req(note)), NEED)
LINKS["1"]["password_hash"] = None
check("removed password: open", ask(R.new_challenge, "1", req())[0], 200)
LINKS["1"]["password_hash"] = HASH

codes = [ask(P.unlock_public_form, "2", req(ip="198.51.100.9"), {"password": "wrong %d" % i})[0] for i in range(6)]
check("five wrong ones, then wait", codes, [403] * 5 + [429])
check("...the right one waits too", ask(P.unlock_public_form, "2", req(ip="198.51.100.9"), {"password": "wiosna 2027"})[0], 429)
check("...another visitor does not", ask(P.unlock_public_form, "2", req(ip="198.51.100.10"), {"password": "wiosna 2027"})[0], 200)
check("...nor the same address on another link", ask(P.unlock_public_form, "1", req(ip="198.51.100.9"), {"password": "wiosna 2027"})[0], 200)

LINKS["1"]["require_login"] = True
R._optional_user = lambda request: None
check("sign-in is asked before the password", ask(R.new_challenge, "1", req()), (401, {"loginRequired": True}))
check("...also on the way to unlock", ask(P.unlock_public_form, "1", req(), {"password": "wiosna 2027"}), (401, {"loginRequired": True}))

# ── B ────────────────────────────────────────────────────────────────────
DSN = os.environ.get("EDABLO_TEST_PG_DSN")
if not DSN:
    print("SKIPPED B: EDABLO_TEST_PG_DSN is not set")
else:
    import importlib
    import psycopg2
    pg = lambda *a, **kw: psycopg2.connect(DSN)          # noqa: E731
    importlib.reload(R)
    R.pg_connect = L.pg_connect = M.pg_connect = pg
    R._link_url = lambda tenant, token: "https://x/f/" + token
    L._link_url = R._link_url
    L._ensure_table = R._ensure_table
    L._link_unrestricted = lambda current: True
    L._require_link_table = L._require_panel_link_right = lambda *a, **k: None
    M.require_table_in_tenant = lambda *a: None
    R._fields_for = M._fields_for = lambda tid: [{"name": "Title", "type": "text"}]
    ME = {"tenant_id": "t2733", "session": {"login": "a@x"}}
    R._ensure_table()
    made = M.mint_link("t2733", "a@x", {"mode": "create", "tableId": 10, "editableFields": ["Title"], "password": "wiosna 2027"})
    plain = M.mint_link("t2733", "a@x", {"mode": "create", "tableId": 10, "editableFields": ["Title"], "password": ""})

    def listed():
        rows = L.list_public_links(tableId=10, rowId=None, mode="create", current=ME)["links"]
        return {r["id"]: r for r in rows}
    rows = listed()
    check("list: which link has a password", [rows[made["id"]]["hasPassword"], rows[plain["id"]]["hasPassword"]], [True, False])
    check("list and mint never carry the hash or the password", any(x in repr((rows, made)) for x in ("$2", "wiosna")), False)
    check("stored as a hash", R._load_link(made["token"])["password_hash"][:3], "$2b")
    check("set on an old link", L.set_link_password(plain["id"], {"password": "nowe haslo"}, ME), {"ok": True, "hasPassword": True})
    check("...and asked for", ask(R._login_gate, R._load_link(plain["token"]), req()), NEED)
    check("removed", (L.set_link_password(plain["id"], {"password": ""}, ME)["hasPassword"], R._load_link(plain["token"])["password_hash"]), (False, None))
    check("too short: nothing changes", (ask(L.set_link_password, made["id"], {"password": "ab"}, ME)[0], listed()[made["id"]]["hasPassword"]), (400, True))
    check("another company's link: not found", ask(L.set_link_password, made["id"], {"password": "nowe haslo"}, {**ME, "tenant_id": "zz"})[0], 404)
    with pg() as c, c.cursor() as cur:
        cur.execute("DELETE FROM panel.form_links WHERE tenant_id='t2733'")

print("\n%d passed, %d failed" % (len(PASS), len(FAIL)))
sys.exit(1 if FAIL else 0)
