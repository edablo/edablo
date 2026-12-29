#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2638 -- a public form is sent once, by its page, and only so often a day.

  A. (no database) what the server says to a send without a challenge, with a foreign, an
     expired, an unsolved and a too fast one, and with the trap filled: the same answer,
     and nothing is written. The browser's solver (utils/formProof.js) against the server.
  B. (real Postgres, EDABLO_TEST_PG_DSN) the real tables: once, twice, twenty at the same
     moment; the ceiling per day under parallel sends; one message to the owner.

Replaced: Baserow (a row is one entry in ROWS) and the table's field list.

  EDABLO_TEST_PG_DSN="host=127.0.0.1 port=55438 user=postgres dbname=postgres" \\
  python3 backend/scripts/test_public_form_guard.py
"""
import asyncio
import hashlib
import io
import os
import subprocess
import sys
import threading
import time
from types import SimpleNamespace as NS

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.environ.setdefault("BASEROW_URL", "http://localhost")

from fastapi import HTTPException                       # noqa: E402
from backend import notifications as N                  # noqa: E402
from backend import public_form_guard as G              # noqa: E402
from backend import public_form_uses as S               # noqa: E402
from backend import router_public_form as R             # noqa: E402
from backend import router_public_links as L            # noqa: E402
from backend import router_public_upload as U           # noqa: E402
from backend import tenant_users                        # noqa: E402

PASS, FAIL = 0, []


def check(label, got, want=True):
    global PASS
    if got == want:
        PASS += 1
    else:
        FAIL.append(f"{label}\n     got  {got!r}\n     want {want!r}")


ROWS, LOG, OUT = [], io.StringIO(), sys.stdout
sys.stdout = sys.stderr = LOG      # once for all: threads share it; OUT is for the result
LINK = {"id": 1, "tenant_id": "t", "table_id": 10, "mode": "create", "created_by": "a@x", "prefill": {},
        "editable_fields": ["Title"], "form_id": None, "label": "Bugs", "max_per_day": None, "require_login": False}
R._rate_limit = U._rate_limit = lambda request: None
R._load_link = lambda token: {**LINK, "id": int(token)}
R._guard_public = U._guard_public = lambda link, request: None
R._public_create_or_update = lambda *a: ROWS.append(a[4])


def solve(challenge, bits=G.BITS):
    cid, n = challenge.split(".")[0], 0
    while int.from_bytes(hashlib.sha256(f"{cid}:{n}".encode()).digest()[:4], "big") >> (32 - bits):
        n += 1
    return f"{challenge};{n}"


def proof(link_id=1, age=10):
    """A solved challenge handed out `age` seconds ago."""
    real, now = time.time, time.time()
    G.time.time = lambda: now - age
    try:
        challenge = G.issue({"id": link_id})["challenge"]
    finally:
        G.time.time = real
    return solve(challenge)


def send(token="1", values=None, **body):
    try:
        return 200, R.submit_public_form(token, None, {"values": values or {"Title": "x"}, **body})
    except HTTPException as e:
        return e.status_code, e.detail


def together(n, job):
    out, gate = [], threading.Barrier(n)

    def run(i):
        gate.wait()
        out.append(job(i))
    ts = [threading.Thread(target=run, args=(i,)) for i in range(n)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    return out


# ── A ─────────────────────────────────────────────────────────────
NO = (409, {"code": "public_form_refused", "params": {}})
real_take = G._take
G._take = lambda link, statement, cid, ends: None      # the database would say yes
unsolved = G.issue({"id": 1})["challenge"]
n = 0
while not int.from_bytes(hashlib.sha256(f"{unsolved.split('.')[0]}:{n}".encode()).digest()[:4], "big") >> (32 - G.BITS):
    n += 1
good = proof()
cid, stamp, sig = good.split(";")[0].split(".")
for why, body in {
        "no challenge at all (a script that only posts)": {},
        "an empty one": {"proof": ""},
        "not a text": {"proof": {"a": 1}},
        "nonsense": {"proof": "a.b.c;d"},
        "digits that are not ASCII": {"proof": f"{cid}.\u0663.{sig};1"},
        "a challenge of another link": {"proof": proof(link_id=2)},
        "an expired one": {"proof": proof(age=G.TTL_S + 5)},
        "an expired one with a newer time written in": {"proof": good.replace(stamp, str(int(stamp) + 9000))},
        "too fast": {"proof": proof(age=1)},
        "not solved": {"proof": f"{G.issue({'id': 1})['challenge']};x"},
        "a wrong number": {"proof": f"{unsolved};{n}"},
        "the trap filled": {"proof": proof(), "info": "http://spam"}}.items():
    check(f"refused: {why}", send(**body), NO)
check("...and no row was written", ROWS, [])
check("the reasons are in the log", all(w in LOG.getvalue() for w in
      ("no challenge", "not a challenge of this link", "ran out", "too fast", "trap filled")))
check("control: an ordinary send passes the same checks", G._checked({"id": 1}, proof())[0] != "")
G._take = real_take


def broken(*a, **kw):
    raise OSError("database away")


keep, G.pg_connect = G.pg_connect, broken
check("a database that cannot answer: refused, not let through", send(proof=proof()), NO)
G.pg_connect = keep
check("...and still no row", ROWS, [])

js = """import {sha256Head, createProofs} from %r;
import {createHash} from 'node:crypto';
for (let n = 0; n < 3000; n++) { const s = 'x'.repeat(n %% 48) + ':' + n;
  if (sha256Head(s) !== createHash('sha256').update(s).digest().readUInt32BE(0)) throw new Error(s); }
const g = (c, ttlMs = 1800000) => ({challenge: c, bits: 12, waitMs: 40, ttlMs});
const log = []; let k = 0; const renew = async () => { log.push('renew'); return g('new' + (++k) + '.1.s'); };
const say = (x) => console.log(JSON.stringify(x));
const refused = Object.assign(new Error('no'), {code: 'public_form_refused'});
let p = createProofs(g('one.1.s'), renew); const t0 = Date.now();
say([(await p(async x => ({x}), true)).x, Date.now() - t0 >= 38, log.length]);
say((await p(async x => ({x, canRepeat: false}), true)).x.split('.')[0]);
log.length = 0; p = createProofs(g('old.1.s', 1), renew);
say([(await p(async x => ({x}), false)).x.split('.')[0], log]);
log.length = 0; p = createProofs(g('bad.1.s'), renew); let tries = 0;
say([await p(async x => { tries++; if (x.startsWith('bad')) throw refused; return 'sent'; }, true), tries]);
p = createProofs(g('bad.1.s'), renew); tries = 0;
say(await p(async () => { tries++; throw refused; }, true).catch(e => [e.code, tries]));
let away = true; p = createProofs(g('old.1.s', 1), async () => { if (away) { away = false; throw new Error('offline'); } return g('back.1.s'); });
say([await p(async () => 1, true).catch(e => e.message), (await p(async x => ({x, canRepeat: false}), true)).x.split('.')[0]]);
""" % os.path.join(ROOT, "frontend/src/utils/formProof.js")
run = subprocess.run(["node", "--input-type=module", "-e", js], capture_output=True, text=True, timeout=60)
out = run.stdout.split("\n")
check("the browser's solver runs, and its SHA-256 is SHA-256 (3000 texts)", run.returncode and run.stderr[-300:], 0)
if run.returncode == 0:
    import json
    out = [json.loads(x) for x in out if x]
    answer = out[0][0].split(";")
    check("browser: solved as the server asks", int.from_bytes(hashlib.sha256(f"one:{answer[1]}".encode()).digest()[:4], "big") >> 20, 0)
    check("browser: waits out the minimum time; the next challenge is fetched once", out[0][1:], [True, 1])
    check("browser: a second send takes a new challenge", out[1], "new1")
    check("browser: a challenge that ran out is replaced before sending", out[2], ["new2", ["renew"]])
    check("browser: refused once -> a new one, sent again by itself", out[3], ["sent", 2])
    check("browser: refused twice -> the visitor is told, no endless loop", out[4], ["public_form_refused", 2])
    check("browser: offline while renewing -> an error, and the next press works", out[5], ["offline", "back"])

# ── B ─────────────────────────────────────────────────────────────
DSN = os.environ.get("EDABLO_TEST_PG_DSN")
if not DSN:
    print("SKIPPED B: EDABLO_TEST_PG_DSN is not set", file=OUT)
else:
    import psycopg2
    pg = lambda *a, **kw: psycopg2.connect(DSN)   # noqa: E731
    G.pg_connect = S.pg_connect = R.pg_connect = L.pg_connect = N.pg_connect = pg

    def q(sql, args=(), rows=True):
        c = pg()
        with c, c.cursor() as cur:
            cur.execute(sql, args)
            got = cur.fetchall() if rows else None
        c.close()
        return got
    q("DROP TABLE IF EXISTS panel.form_links, panel.form_challenges, panel.form_link_days, panel.notifications",
      rows=False) if q("SELECT 1 FROM pg_namespace WHERE nspname='panel'") else None
    R._ensure_table()
    for i in range(1, 9):
        q("INSERT INTO panel.form_links (token, tenant_id, table_id, mode, editable_fields, label, created_by, max_uses, expires_at) "
          "VALUES (%s,'t',10,'create','[\"Title\"]',%s,'a@x',%s, now() + interval '1 day')", (f"tok{i}", "Bugs", 3 if i == 5 else None), rows=False)
    link = lambda i: {**LINK, "id": i, **dict(zip(("max_per_day",), q("SELECT max_per_day FROM panel.form_links WHERE id=%s", (i,))[0]))}  # noqa: E731
    R._load_link = lambda token: link(int(token))
    ROWS.clear()
    p = proof()
    check("an ordinary send: saved", send(proof=p), (200, {"ok": True, "canRepeat": True}))
    check("...exactly one row", len(ROWS), 1)
    check("the same challenge again: refused with the same answer", send(proof=p), NO)
    p = proof()
    got = together(20, lambda i: send(proof=p)[0])
    check("twenty sends of one challenge at the same moment: one passes", sorted(got), [200] + [409] * 19)
    check("...one row more", len(ROWS), 2)

    # files
    req = lambda pr: NS(headers={G.HEADER: pr} if pr else {})   # noqa: E731

    def upload(pr):
        U._load_link, U._rate_ok = lambda t: link(1), lambda *a: True
        U._login_gate = lambda l, r: None
        try:
            asyncio.run(U.upload_for_public_form("1", req(pr)))
        except HTTPException as e:
            return e.status_code, e.detail
        except Exception as e:                           # past the guard: this fake request has no body
            return "in", type(e).__name__
    check("a file without a challenge: refused", upload(None), NO)
    p = proof()
    check("a file with one: let in", upload(p)[0], "in")
    check("...the submit after it still works", send(proof=p)[0], 200)
    check("...and no file after the submit", upload(p), NO)
    p = proof()

    def let_in(i):
        try:
            G.allow_file({"id": 1}, req(p))
            return True
        except HTTPException:
            return False
    check(f"thirty files on one challenge at once: {G.MAX_FILES} pass", sum(together(30, let_in)), G.MAX_FILES)
    q("INSERT INTO panel.form_challenges (id, expires_at) VALUES ('old', now() - interval '2 hours')", rows=False)
    send(proof=proof())
    check("old challenges are swept", q("SELECT count(*) FROM panel.form_challenges WHERE id='old'"), [(0,)])

    # the ceiling
    TOLD = []
    N.notify_role = lambda role, kind, title, tenant, **kw: TOLD.append((role, kind, title))
    N.notify = lambda who, kind, title, **kw: TOLD.append((who, kind, title))
    USERS = {"a@x": {"active": True, "roles": ["role1"]}, "own@x": {"active": True, "roles": ["owner"]}}
    tenant_users.get_tenant_user = lambda e, t: USERS.get(e)
    FULL = (429, {"code": "public_form_full", "params": {}})
    q("UPDATE panel.form_links SET max_per_day=5 WHERE id=2", rows=False)
    ROWS.clear()
    proofs = [proof(link_id=2) for _ in range(12)]
    got = together(12, lambda i: send("2", proof=proofs[i]))
    check("a ceiling of 5, twelve at once: five saved, seven told to come back", (len(ROWS), got.count(FULL)), (5, 7))
    check("one message to the owners and one to the author, not one per refusal", sorted(TOLD),
          sorted((w, "form_full", 'Public form "Bugs" is full for today') for w in ("owner", "a@x")))
    check("the page says so before anybody types", (S.is_full(link(2)), S.is_full(link(1))), (True, False))
    q("UPDATE panel.form_links SET max_per_day=6 WHERE id=2", rows=False)
    check("raised to 6: one more goes in", send("2", proof=proof(link_id=2))[0], 200)
    q("UPDATE panel.form_link_days SET day = day - 1 WHERE link_id=2", rows=False)
    check("the next day it is open again", (S.is_full(link(2)), send("2", proof=proof(link_id=2))[0]), (False, 200))

    def fails(*a):
        raise HTTPException(status_code=422, detail={"Title": {"code": "required", "params": {}}})
    keep, R._public_create_or_update = R._public_create_or_update, fails
    check("a submission that is not saved", send("3", proof=proof(link_id=3))[0], 422)
    R._public_create_or_update = keep
    check("...gives its place back", q("SELECT used FROM panel.form_link_days WHERE link_id=3"), [(0,)])
    check("no ceiling set: the default", S.per_day(link(3)), 200)
    keep, S.pg_connect = S.pg_connect, broken
    check("a counter that cannot answer: not saved, the ordinary sentence", send("4", proof=proof(link_id=4)),
          (502, {"code": "public_form_save_failed", "params": {}}))
    S.pg_connect = keep
    ROWS.clear()
    got = [send("5", proof=proof(link_id=5))[0] for _ in range(4)]
    check("Max submissions works as before: 3, then the dead-link answer", (got, len(ROWS)), ([200, 200, 200, 404], 3))

    # a link that exists: change the number, through the door Revoke uses
    L._require_link_table = lambda *a, **kw: None
    L._link_unrestricted = lambda cur: cur["who"] == "owner"
    who = lambda name: {"who": name, "tenant_id": "t", "session": {"login": name}}  # noqa: E731

    def change(cur, value, link_id=6):
        try:
            return L.set_link_max_per_day(link_id, {"maxPerDay": value}, cur)
        except HTTPException as e:
            return e.status_code
    check("the owner changes it", (change(who("owner"), "50"), link(6)["max_per_day"]), ({"ok": True, "maxPerDay": 50}, 50))
    check("the author too", change(who("a@x"), 7), {"ok": True, "maxPerDay": 7})
    check("a colleague may not", (change(who("b@x"), 9), link(6)["max_per_day"]), (403, 7))
    check("nor another tenant", change({**who("owner"), "tenant_id": "u"}, 9), 404)
    check("empty = the default", (change(who("owner"), ""), link(6)["max_per_day"]), ({"ok": True, "maxPerDay": 200}, None))
    check("nonsense is refused", [change(who("owner"), v) for v in (0, -1, "x", 1.5, True, 10**6)], [400] * 6)
    check("Revoke still works", (L.revoke_public_link(6, who("owner")), change(who("owner"), 5)), ({"ok": True}, 404))

sys.stdout, sys.stderr = OUT, sys.__stderr__
print(f"{PASS} passed, {len(FAIL)} failed")
for f in FAIL:
    print("  FAIL", f)
sys.exit(1 if FAIL else 0)
