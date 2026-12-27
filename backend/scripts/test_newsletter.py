#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2641 -- the newsletter of edablo.com, through its real routes.

  A. (no database) off without its settings and at other addresses; what a script gets; that
     opening a link changes nothing; the bytes of List-Unsubscribe; the text of an issue.
  B. (real Postgres, EDABLO_TEST_PG_DSN) sign up, confirm, unsubscribe; the same answer for
     every address; the limits; 7 days; a mailing that stops in the middle and goes on.

Replaced: Baserow's HTTP side (it writes the same Postgres table the code reads) and SMTP.
Every address here ends in .example.

  EDABLO_TEST_PG_DSN="host=127.0.0.1 port=55438 user=postgres dbname=postgres" \\
  python3 backend/scripts/test_newsletter.py
"""
import hashlib
import io
import os
import re
import sys
import tempfile
import threading
import time
from types import SimpleNamespace as NS

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.environ.setdefault("BASEROW_URL", "http://localhost")
for name in [n for n in os.environ if n.startswith("NEWSLETTER_")] + ["EDABLO_SELF_HOSTED", "EDABLO_MODE"]:
    os.environ.pop(name, None)

from fastapi import FastAPI, HTTPException                             # noqa: E402
from fastapi.testclient import TestClient               # noqa: E402
from backend import mail_smtp, mailer                   # noqa: E402
from backend import newsletter as nl                    # noqa: E402
from backend import newsletter_send as S                # noqa: E402
from backend import public_form_guard as G              # noqa: E402
from backend import public_form_uses as U               # noqa: E402
from backend import router_newsletter as R              # noqa: E402

PASS, FAIL = 0, []


def check(label, got, want=True):
    global PASS
    if got == want:
        PASS += 1
    else:
        FAIL.append(f"{label}\n     got  {got!r}\n     want {want!r}")


OUT, LOG = sys.stdout, io.StringIO()
sys.stdout = sys.stderr = LOG
import logging                                          # noqa: E402
logging.basicConfig(stream=LOG, force=True)

SETTINGS = {"NEWSLETTER_TABLE_ID": "900", "NEWSLETTER_BASEROW_TOKEN": "tok", "NEWSLETTER_KEY": "k" * 32,
            "NEWSLETTER_URL": "https://news.example", "NEWSLETTER_SMTP_HOST": "smtp.example",
            "NEWSLETTER_SMTP_FROM": "edablo <newsletter@news.example>"}
app = FastAPI()
app.include_router(R.router)
web = TestClient(app, base_url="https://news.example")
R.management_tenant_id = lambda: "t"
R._ASK.limit = R._OPEN.limit = 10 ** 6                  # the limit per visitor has its own check

# ── A ─────────────────────────────────────────────────────────────
check("not set up: the routes do not exist", [web.get("/newsletter/challenge").status_code, web.post("/newsletter/sign-up", json={}).status_code], [404, 404])
os.environ.update(SETTINGS)
for name in ("NEWSLETTER_TABLE_ID", "NEWSLETTER_BASEROW_TOKEN", "NEWSLETTER_KEY", "NEWSLETTER_SMTP_HOST"):
    keep = os.environ.pop(name)
    check(f"without {name}: off", nl.settings(), None)
    os.environ[name] = keep
os.environ["EDABLO_SELF_HOSTED"] = "1"
check("a self-hosted installation: off, whatever its .env says", nl.settings(), None)
del os.environ["EDABLO_SELF_HOSTED"]
cfg = nl.settings()
check("at a client's address: 404", web.get("/newsletter/challenge", headers={"host": "acme.example"}).status_code, 404)
check("at its own: a challenge", web.get("/newsletter/challenge").status_code, 200)


def proof(age=10):
    real, now = time.time, time.time()
    G.time.time = lambda: now - age
    try:
        challenge = G.issue({"id": -1})["challenge"]
    finally:
        G.time.time = real
    cid, n = challenge.split(".")[0], 0
    while int.from_bytes(hashlib.sha256(f"{cid}:{n}".encode()).digest()[:4], "big") >> (32 - G.BITS):
        n += 1
    return f"{challenge};{n}"


def sign_up(email, **body):
    r = web.post("/newsletter/sign-up", json={"email": email, **({"proof": proof()} if "proof" not in body else {}), **body})
    return r.status_code, r.json()


NO = (409, {"detail": G.REFUSED})
check("a script that only posts: refused", sign_up("a@people.example", proof=""), NO)
check("the trap filled: refused with the same sentence", sign_up("a@people.example", info="x"), NO)
BAD = (422, {"detail": R.NOT_AN_ADDRESS})
check("not an address", [sign_up(x) for x in ("", "a", "a@b", None, 5, ["a@people.example"], "a@people.example,b@people.example",
                                              "a@people.example\nBcc: b@people.example", "x" * 250 + "@people.example")], [BAD] * 9)
check("the address is kept in one spelling", nl.clean("  Anna@People.Example "), "anna@people.example")

ROW = {"id": 7, "email": "anna@people.example", "signed": None, "confirmed": None}
keep_one, keep_call, calls = nl.one, nl._call, []
nl.one = lambda c, row_id: ROW if row_id == 7 else None
nl._call = lambda c, method, path, body=None: calls.append(method)
url = nl.link(cfg, "confirm", 7, ROW["email"])
path = url.replace("https://news.example", "")
check("the link does not name the address", "anna" in url or "people" in url, False)
page = web.get(path)
check("opening the link: a page with a button, nothing changed", (page.status_code, page.text.count("<button"), calls), (200, 1, []))
check("no script on it, not kept, not searched", ("<script" in page.text, page.headers["cache-control"], page.headers["x-robots-tag"],
      page.headers["referrer-policy"]), (False, "no-store", "noindex, nofollow", "no-referrer"))
check("HEAD, as mail scanners send it, changes nothing", (web.head(path).status_code in (200, 405), calls), (True, []))
old = nl.token(cfg, "confirm", 7, ROW["email"], now=time.time() - 7 * 86400 - 60)
bad = {"too old": old, "too old with a newer time": old.replace(old.split(".")[1], str(int(time.time()))),
       "another row": path.split("/")[-1].replace("7.", "8.", 1), "made for unsubscribing": nl.token(cfg, "unsubscribe", 7, ROW["email"]),
       "for another address in this row": nl.token(cfg, "confirm", 7, "b@people.example"), "nonsense": "x", "huge": "9" * 20 + ".1.a", "not ASCII": "7.\u0663.a"}
for why, tok in bad.items():
    r = web.post(f"/newsletter/confirm/{tok}")
    check(f"confirm, {why}: refused kindly, nothing changed", (r.status_code, "sign up again" in r.text, calls), (410, True, []))
ROW["email"] = "<b>x</b>@people.example"
page = web.get("/newsletter/confirm/" + nl.token(cfg, "confirm", 7, ROW["email"]))
check("text from the table stays text", ("<b>x" in page.text, "&lt;b&gt;x" in page.text), (False, True))


def away(*a, **kw):
    raise nl.Unavailable("GET: HTTP 502")


nl.one = away
check("Baserow away: 'later', and never 'confirmed'", [web.request(m, path).status_code for m in ("GET", "POST")], [503, 503])
nl.one, nl._call = keep_one, keep_call


def says(exc):
    def client(*a, **kw):
        raise exc
    nl._br_user_write = client
    try:
        return nl._call(cfg, "POST", "/x", {"Email": "anna@people.example"})
    except nl.Unavailable as e:
        return str(e)


check("what Baserow answers does not come along, it could hold the address",
      [says(HTTPException(422, {"Email": "anna@people.example"})), says(nl._DeadUserToken("x"))], ["POST: HTTP 422", "POST: Baserow does not know the key"])

long_url = "https://news.example/newsletter/unsubscribe/" + nl.token(cfg, "unsubscribe", 123456, "x@people.example")
msg = S.message(cfg, "Big news: \u017c\u00f3\u0142w", "Hello,\n\nread https://news.example/a.\nBye <b>", long_url)
raw = mail_smtp.build("edablo <n@news.example>", "x@people.example", **msg).as_bytes().decode()
check("List-Unsubscribe leaves in one piece, not as an encoded word", f"\nList-Unsubscribe: <{long_url}>\n" in raw)
check("one click", "\nList-Unsubscribe-Post: List-Unsubscribe=One-Click\n" in raw)
check("one recipient, nobody in copy", (raw.count("\nTo: "), "\nCc:" in raw or "\nBcc:" in raw), (1, False))
check("the link and the reason stand in the text", (long_url in msg["text"], "because you signed up on" in msg["text"]), (True, True))
check("HTML: a link without the full stop, other text stays text, no picture",
      ('<a href="https://news.example/a">' in msg["html"], "&lt;b&gt;" in msg["html"], "<img" in msg["html"]), (True, True, False))
tmp = tempfile.mkdtemp()
ISSUE = os.path.join(tmp, "2027-01-test.txt")


def write(text):
    with open(ISSUE, "w", encoding="utf-8") as handle:
        handle.write(text)


def refused(fn, *a, **kw):
    try:
        fn(*a, **kw)
    except S.Refused as e:
        return str(e)[:30]


write("Hello without a subject")
check("an issue without a subject is refused", bool(refused(S.load, ISSUE)))
write("Subject: Big news\n\nHello,\n\nwe did it.\n")
check("an issue", S.load(ISSUE), ("2027-01-test", "Big news", "Hello,\n\nwe did it."))
check("no postal address: no mailing", refused(S.send, cfg, ISSUE, "the maintainer"), "NEWSLETTER_POSTAL_ADDRESS is e")
check("the consent text has its version", nl.CONSENT_VERSION in nl.CONSENT_TEXTS)

# ── B ─────────────────────────────────────────────────────────────
DSN = os.environ.get("EDABLO_TEST_PG_DSN")
if not DSN:
    print("SKIPPED B: EDABLO_TEST_PG_DSN is not set", file=OUT)
else:
    import psycopg2
    from backend import notifications as N, tenant_users
    pg = lambda *a, **kw: psycopg2.connect(DSN)   # noqa: E731
    nl.pg_connect = G.pg_connect = U.pg_connect = pg
    TOLD = []
    N.notify_role = lambda role, kind, title, tenant, **kw: TOLD.append((role, title, kw["body"]))
    tenant_users.get_tenant_user = lambda e, t: None

    def q(sql, args=()):
        return nl.run(sql, args, rows=sql.lstrip().upper().startswith("SELECT"))
    q("CREATE SCHEMA IF NOT EXISTS panel")
    q("DROP TABLE IF EXISTS public.database_table_900, panel.newsletter_asks, panel.newsletter_issues, panel.newsletter_sent, "
      "panel.form_challenges, panel.form_link_days")
    G._ready = U._ready = False
    q("CREATE TABLE public.database_table_900 (id serial PRIMARY KEY, trashed boolean NOT NULL DEFAULT false, "
      "field_1 text, field_2 timestamptz, field_3 timestamptz, field_4 text)")
    COLS = dict(zip(nl.FIELDS, ("field_1", "field_2", "field_3", "field_4")))
    SEEN, KIND = [], ["email"]

    def baserow(path, method, body, token, timeout=30):
        """Baserow's rows API as far as it is used, with a key that has no right to read rows."""
        SEEN.append(f"{method} {path}")
        if token != "tok" or "/table/900/" not in path or (method == "GET" and "/fields/" not in path):
            raise HTTPException(502, "Baserow 401")
        if method == "GET":
            return [{"id": int(c[6:]), "name": n, "type": KIND[0] if n == "Email" else "date"} for n, c in COLS.items()] + [{"id": 9, "name": "No"}]
        m = re.search(r"/table/900/(\d+)/", path)
        if method == "DELETE":
            row = q("UPDATE public.database_table_900 SET trashed = true WHERE id = %s AND NOT trashed RETURNING id", (m[1],))
        else:
            names, values = [COLS[k] for k in body], list(body.values())
            row = (q(f"INSERT INTO public.database_table_900 ({','.join(names)}) VALUES ({','.join(['%s'] * len(names))}) RETURNING id", values)
                   if method == "POST" else
                   q(f"UPDATE public.database_table_900 SET {','.join(n + '=%s' for n in names)} WHERE id = {int(m[1])} AND NOT trashed RETURNING id", values))
        if not row:
            raise HTTPException(404, "Baserow 404: ERROR_ROW_DOES_NOT_EXIST")
        return {"id": row[0]}
    nl._br_user_write = baserow
    try:
        nl._cols(cfg)
    except nl.Unavailable as e:
        check("a column that may refuse an address (and so log it) is refused itself", "Single line text" in str(e))
    KIND[0] = "text"
    MAILS, ANSWER = [], {}

    def smtp(c, to, subject, html="", text="", headers=None):
        answer = ANSWER.get(to, (mailer.DELIVERED, ""))
        answer = answer.pop(0) if isinstance(answer, list) else answer
        if isinstance(answer, BaseException):
            raise answer
        MAILS.append(NS(to=to, subject=subject, text=text, headers=headers, ok=answer[0] == mailer.DELIVERED))
        return answer
    mail_smtp.send = smtp
    rows = lambda: q("SELECT field_1, field_3 IS NOT NULL FROM public.database_table_900 WHERE NOT trashed ORDER BY id")  # noqa: E731
    in_mail = lambda m, what: re.search(rf"https://news\.example(/newsletter/{what}/\S+)", m.text)[1]  # noqa: E731
    OK = (200, {"ok": True})

    check("a new address", sign_up("Anna@People.example"), OK)
    check("...one row, not confirmed, one mail to it", (rows(), [m.to for m in MAILS]), ([("anna@people.example", False)], ["anna@people.example"]))
    check("...with the version of the consent text", q("SELECT field_4, field_2 IS NOT NULL FROM public.database_table_900"), [(nl.CONSENT_VERSION, True)])
    check("a waiting address: the same answer, no second mail", (sign_up("anna@people.example"), len(MAILS), len(rows())), (OK, 1, 1))
    first = in_mail(MAILS[0], "confirm")
    check("opened three times: still not confirmed", ([web.get(first).status_code for _ in range(3)], rows()), ([200] * 3, [("anna@people.example", False)]))
    check("the button confirms", ("on the list" in web.post(first).text, rows()), (True, [("anna@people.example", True)]))
    check("a used link: refused kindly", (web.get(first).status_code, web.post(first).status_code), (410, 410))
    q("DELETE FROM panel.newsletter_asks")
    check("a confirmed address: the same answer, no mail", (sign_up("ANNA@people.example"), len(MAILS), rows()), (OK, 1, [("anna@people.example", True)]))

    def later(hours):
        q("UPDATE panel.newsletter_asks SET last_at = last_at - make_interval(hours => %s)", (hours,))
    MAILS.clear()
    for _ in range(6):
        sign_up("bob@people.example")
        later(25)
    check("asked for on six days: three mails, then none", (len(MAILS), len(rows())), (3, 2))
    MAILS.clear()
    gate, got = threading.Barrier(12), []
    proofs = [proof() for _ in range(12)]

    def at_once(i):
        gate.wait()
        got.append(sign_up("carl@people.example", proof=proofs[i]))
    ts = [threading.Thread(target=at_once, args=(i,)) for i in range(12)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    check("twelve sign-ups of one address at once: one row, one mail, twelve equal answers",
          (got, [r[0] for r in rows()].count("carl@people.example"), len(MAILS)), ([OK] * 12, 1, 1))

    ANSWER["gone@people.example"] = (mailer.PERMANENT, "SMTP 550")
    check("an address the server refuses for good: the same answer, no row stays", (sign_up("gone@people.example"), "gone@people.example" in dict(rows())), (OK, False))
    ANSWER["dora@people.example"] = [(mailer.TRANSIENT, "no answer")]
    MAILS.clear()
    sign_up("dora@people.example")
    ANSWER.pop("dora@people.example")
    sign_up("dora@people.example")
    check("our mail server was away: the next try sends at once", [m.ok for m in MAILS], [False, True])
    ANSWER["eve@people.example"] = [RuntimeError("bug")]
    check("something breaks behind the answer: the visitor sees nothing of it", sign_up("eve@people.example"), OK)
    check("no address in the log or in a URL", [w for w in ("people.example",) if w in LOG.getvalue() or w in " ".join(SEEN)], [])

    q("DELETE FROM public.database_table_900")
    q("INSERT INTO public.database_table_900 (field_1, field_2, field_3) VALUES ('six@x.example', now() - interval '6 days', NULL), "
      "('seven@x.example', now() - interval '7 days 2 hours', NULL), ('old@x.example', now() - interval '90 days', now())")
    check("after 7 days: only the unconfirmed one goes", (nl.sweep(cfg), rows()), (1, [("six@x.example", False), ("old@x.example", True)]))

    U.per_day = lambda link: 3
    q("DELETE FROM panel.form_link_days")
    got = [sign_up(f"n{i}@people.example")[0] for i in range(5)]
    check("the ceiling of all sign-ups in a day: then 'come back tomorrow', one message to the owners", (got, len(TOLD)), ([200, 200, 200, 429, 429], 1))
    check("...which does not send them to a window that has nothing to do with it", "Public link" in TOLD[0][2], False)
    R._ASK.limit = 2
    R._ASK.clear()
    check("the limit per visitor", [web.get("/newsletter/challenge").status_code for _ in range(3)], [200, 200, 429])

    # the setup check
    q("DELETE FROM public.database_table_900")
    check("setup check: says ok, names the missing address, leaves no row", (S.check(cfg).split(".")[0], "MISSING" in S.check(cfg), rows()),
          ("table, fields and key: ok", True, []))
    real = nl._br_user_write

    def no_change(path, method, *a, **kw):
        if method == "PATCH":
            raise HTTPException(502, "Baserow 401")
        return real(path, method, *a, **kw)
    nl._br_user_write = no_change
    try:
        S.check(cfg)
        said = ""
    except nl.Unavailable as e:
        said = str(e)
    nl._br_user_write = real
    check("setup check: a key that may not change rows is found, and its row is gone", (said, rows()), ("PATCH: HTTP 502", []))

    # the mailing
    q("DELETE FROM public.database_table_900")
    PEOPLE = [f"p{i}@x.example" for i in range(6)]
    for p in PEOPLE:
        q("INSERT INTO public.database_table_900 (field_1, field_2, field_3) VALUES (%s, now(), now())", (p,))
    q("INSERT INTO public.database_table_900 (field_1, field_2) VALUES ('waiting@x.example', now())")
    os.environ["NEWSLETTER_POSTAL_ADDRESS"] = "Test Company\\nTest Street 1"
    cfg = nl.settings()
    quiet = {"pause": 0, "say": lambda *a: None}
    MAILS.clear()
    check("no test mail: refused", refused(S.send, cfg, ISSUE, "the maintainer", **quiet), "no test mail of exactly this t")
    S.test(cfg, ISSUE, "me@x.example")
    check("the test mail goes to one address only", [m.to for m in MAILS], ["me@x.example"])
    check("...and its unsubscribe link opens the real page", "not on" in web.get(in_mail(MAILS[0], "unsubscribe")).text)
    check("nobody said ok: refused", refused(S.send, cfg, ISSUE, " ", **quiet), "--approved-by is missing: who ")
    write("Subject: Big news\n\nHello,\n\nwe did it again.\n")
    check("the text was changed after the test: refused", refused(S.send, cfg, ISSUE, "the maintainer", **quiet), "no test mail of exactly this t")
    check("...nobody got anything", len(MAILS), 1)
    S.test(cfg, ISSUE, "me@x.example")
    MAILS.clear()

    ANSWER["p2@x.example"] = [KeyboardInterrupt()]               # the run is killed while p2's mail leaves
    try:
        S.send(cfg, ISSUE, "the maintainer", **quiet)
    except KeyboardInterrupt:
        pass
    check("stopped in the middle: two had it", [m.to for m in MAILS], PEOPLE[:2])
    ANSWER.pop("p2@x.example")
    ANSWER["p3@x.example"] = (mailer.PERMANENT, "SMTP 550")
    ANSWER["p4@x.example"] = [(mailer.TRANSIENT, "SMTP 451")]
    ids = dict(q("SELECT field_1, id FROM public.database_table_900"))
    keep, steps = S._claim, []

    def leaves_meanwhile(issue, row_id):
        if row_id == ids["p5@x.example"]:
            web.post(in_mail(first_mail, "unsubscribe"))
            nl.remove(cfg, nl.one(cfg, row_id))
        return keep(issue, row_id)
    first_mail = MAILS[0]
    S._claim = leaves_meanwhile
    done = S.send(cfg, ISSUE, "the maintainer", **quiet)
    S._claim = keep
    check("goes on: nobody again, the unclear one never, the one who left meanwhile not", ([m.to for m in MAILS], done),
          (["p0@x.example", "p1@x.example", "p3@x.example", "p4@x.example"], False))
    ANSWER.pop("p4@x.example")
    check("the one the server did not take gets it now, then everything is done", (S.send(cfg, ISSUE, "the maintainer", **quiet), MAILS[-1].to, len(MAILS)), (True, "p4@x.example", 5))
    check("once more: no mail at all", (S.send(cfg, ISSUE, "the maintainer", **quiet), len(MAILS)), (True, 5))
    states = dict(q("SELECT row_id, state FROM panel.newsletter_sent"))
    check("the ledger knows refused and unclear ones", (states[ids["p3@x.example"]], states[ids["p2@x.example"]]), ("refused", "sending"))
    check("...and names no address", "example" in S.status(ISSUE), False)
    check("the one who unsubscribed with a link from this mail is gone", ids["p0@x.example"] in [r["id"] for r in nl.confirmed(cfg)], False)
    check("unsubscribing twice is no error", "not on our newsletter list" in web.post(in_mail(first_mail, "unsubscribe")).text)
    one_click = web.post(in_mail(MAILS[1], "unsubscribe"), content="List-Unsubscribe=One-Click", headers={"content-type": "application/x-www-form-urlencoded"})
    check("one click of a mail program", (one_click.status_code, ids["p1@x.example"] in [r["id"] for r in nl.confirmed(cfg)]), (200, False))
    check("the header and the text carry the same link", MAILS[1].headers["List-Unsubscribe"], f"<https://news.example{in_mail(MAILS[1], 'unsubscribe')}>")
    check("may sign up again at once after leaving", q("SELECT count(*) FROM panel.newsletter_asks WHERE fingerprint = %s", (nl._fingerprint(cfg, "p1@x.example"),)), [(0,)])

    second = os.path.join(tmp, "2027-02-test.txt")
    with open(second, "w", encoding="utf-8") as f:
        f.write("Subject: More\n\nText.\n")
    S.test(cfg, second, "me@x.example")
    MAILS.clear()
    check("enough for one day: ends, and says it is not done", (S.send(cfg, second, "the maintainer", per_day=S._today() + 1, **quiet), len(MAILS)), (False, 1))
    q("INSERT INTO public.database_table_900 (field_1, field_3) SELECT 'z' || g || '@x.example', now() FROM generate_series(1, 9) g")
    MAILS.clear()
    for i in range(1, 10):
        ANSWER[f"z{i}@x.example"] = (mailer.TRANSIENT, mail_smtp.MAYBE_SENT + ": smtp.example:587")
    S.send(cfg, second, "the maintainer", **quiet)
    check("the server drops the line again and again: three tries, then stop", len([m for m in MAILS if m.to[0] == "z"]), 3)

sys.stdout, sys.stderr = OUT, sys.__stderr__
print(f"{PASS} passed, {len(FAIL)} failed")
for f in FAIL:
    print("  FAIL", f)
sys.exit(1 if FAIL else 0)
