# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2399 + T2403: invite/reset links, the 2FA challenge, mail HTML, file proxy, avatar.

Pure checks run everywhere. The SQL of the hashed invite tokens runs against a
throwaway postgres container when docker is available (the development machine) and is
SKIPPED, said out loud, where it is not (CI has no docker daemon for this):
the statement under test is the one LIVE and beta share a database with, so it
is tested against a real PostgreSQL, never a mock.

Run: python3 backend/scripts/test_t2399_auth_links.py
"""
import os
import subprocess
import sys
import threading
import time
import uuid

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
os.environ.setdefault("BASEROW_URL", "http://localhost")

PASS = FAIL = 0


def ok(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("PASS ", name)
    else:
        FAIL += 1
        print("FAIL ", name, detail)


# ── 2FA challenge: the attempt count holds under parallel calls (T2403 p6) ────
from backend import twofa

tok = twofa.new_challenge("a@example.org", "sandbox", False)
won = []
barrier = threading.Barrier(40)


def _try():
    barrier.wait()
    won.append(twofa.claim_try(tok) is not None)


threads = [threading.Thread(target=_try) for _ in range(40)]
[t.start() for t in threads]
[t.join() for t in threads]
ok("40 parallel code attempts on one challenge: exactly CHALLENGE_MAX_TRIES get through",
   won.count(True) == twofa.CHALLENGE_MAX_TRIES, won.count(True))
ok("...and the challenge is burned afterwards", twofa.peek_challenge(tok) is None)

tok2 = twofa.new_challenge("b@example.org", "sandbox", True)
ch = twofa.peek_challenge(tok2)
ch["tries"] = 99
ok("peek hands out a copy: changing it does not change the stored challenge",
   twofa.claim_try(tok2) is not None)

old_cap = twofa.CHALLENGE_CAP
twofa.CHALLENGE_CAP = len(twofa._CHALLENGES)
try:
    twofa.new_challenge("c@example.org", "sandbox", False)
    ok("a full challenge store refuses the NEW sign-in", False)
except Exception as exc:          # noqa: BLE001
    ok("a full challenge store refuses the NEW sign-in (503)", getattr(exc, "status_code", 0) == 503)
ok("...and keeps the live challenge", twofa.peek_challenge(tok2) is not None)
twofa.CHALLENGE_CAP = old_cap

calls = []
twofa._ON_CHANGE.append(lambda t: calls.append(t))
src = open(os.path.join(ROOT, "backend", "twofa.py"), encoding="utf-8").read()
enable_src = src[src.index("def confirm_enable"):src.index("def verify_code")]
ok("confirm_enable runs the change callbacks (policy cache, T2403 p7)", "_ON_CHANGE" in enable_src)


# ── mail: a workspace name is text, not HTML (T2399 p10) ─────────────────────
from backend import mailer

html = mailer._wrap("Reset", 'Hi <a href="https://evil">click</a>', 'https://x/panel/invite/a"b', "Go")
ok("a tag in the text reaches the mail escaped", "<a href=\"https://evil\">" not in html and "&lt;a href=" in html)
ok("a quote in the link cannot leave the href attribute", 'invite/a"b' not in html and "a&quot;b" in html)
ok("a name with line breaks becomes one line for the subject",
   mailer._one_line("Acme\r\nBcc: x@y") == "Acme Bcc: x@y")


# ── upload type and file proxy (T2403 p3, p4, multipart mime) ────────────────
from backend import router_files as rf

ok("a declared type with a line break is not stored",
   rf._stored_mime(b"plain text", "text/plain\r\nX-Evil: 1") == "application/octet-stream")
ok("a declared type with parameters keeps only type/subtype",
   rf._stored_mime(b"plain text", "text/csv; charset=utf-8") == "text/csv")
ok("bytes still outrank the claim", rf._stored_mime(b"%PDF-1.7 ...", "text/plain") == "application/pdf")
for bad in ("../../etc/passwd", "a/b.jpg", "x.jpg?y=1", "x.jpg#f", "%2e%2e", ".hidden", "a\nb", ""):
    ok("proxy refuses file name %r" % bad, not rf._safe_media_name(bad))
for good in ("Ab12_c0ffee.jpg", "abc_def.", "x_t", "zdjęcie_1.jpeg"):
    ok("proxy accepts file name %r" % good, rf._safe_media_name(good))
q = rf._header_quote('a"; filename*=x\r\n.pdf')
ok("download name cannot close the quoted header value", '"' not in q and "\r" not in q and "\n" not in q)


# ── avatar: the bytes decide the type (T2399 p5) ─────────────────────────────
import io
from PIL import Image
from backend import router_auth

buf = io.BytesIO()
Image.new("RGB", (4, 4), (200, 10, 10)).save(buf, "PNG")
ok("a real PNG is a PNG", router_auth._avatar_type(buf.getvalue()) == "image/png")
ok("HTML sent as image/png is not a picture",
   router_auth._avatar_type(b"<html><script>alert(1)</script></html>") == "")
ok("a truncated image is not a picture", router_auth._avatar_type(buf.getvalue()[:30]) == "")


# ── invite tokens: the SQL, against a real PostgreSQL ────────────────────────
def _stop_container(name):
    try:
        subprocess.run(["docker", "stop", name], capture_output=True, timeout=60)
    except Exception as exc:      # noqa: BLE001
        print("WARN  could not stop %s: %s" % (name, exc))


def _pg_container():
    name = "t2399-pg-%s" % uuid.uuid4().hex[:8]
    try:
        subprocess.run(["docker", "run", "-d", "--rm", "--name", name, "-e", "POSTGRES_PASSWORD=t",
                        "postgres:15"], check=True, capture_output=True, timeout=60)
    except Exception as exc:      # noqa: BLE001
        _stop_container(name)     # a timed-out `docker run` can still have started it
        return None, None, str(exc)
    usable = False
    try:
        # Docker 29 has no .NetworkSettings.IPAddress (T2515)
        ip = subprocess.run(["docker", "inspect", "-f",
                             "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", name],
                            capture_output=True, text=True).stdout.strip()
        if not ip:
            return None, None, "no container address"
        import psycopg2
        for _ in range(60):
            try:
                psycopg2.connect(host=ip, user="postgres", password="t", dbname="postgres",
                                 connect_timeout=2).close()
                usable = True
                return name, ip, ""
            except Exception:     # noqa: BLE001
                time.sleep(1)
        return None, None, "postgres did not start"
    finally:
        if not usable:
            _stop_container(name)


name, ip, why = _pg_container()
if not ip:
    print("SKIP  invite-token SQL: no throwaway postgres here (%s)" % why)
else:
    try:
        import psycopg2
        from backend import invite_tokens as it, tenant_manager as tm, pg

        def _conn(**_kw):
            return psycopg2.connect(host=ip, user="postgres", password="t", dbname="postgres")

        pg.pg_connect = _conn
        tm._pg = _conn
        c = _conn()
        cur = c.cursor()
        cur.execute("CREATE SCHEMA panel")
        cur.execute("CREATE TABLE panel.user_secrets (tenant_id text NOT NULL, user_row_id bigint NOT NULL,"
                    " password_hash text, invite text, invite_exp bigint,"
                    " updated_on timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (tenant_id, user_row_id))")
        c.commit()
        tm._ensure_user_secrets_table = lambda: None
        tm.tenant_users_table = lambda t: (900, {"email": "field_1", "invite": None})

        def row(rid=7):
            cur.execute("SELECT invite, invite_exp, invite_hash FROM panel.user_secrets "
                        "WHERE tenant_id='sandbox' AND user_row_id=%s", (rid,))
            return cur.fetchone()

        exp = int(time.time()) + 3600
        ok("the shipped code is phase 2 (no plaintext written)", it._WRITE_PLAINTEXT is False)
        shipped = it._WRITE_PLAINTEXT
        it._WRITE_PLAINTEXT = True          # phase 1 behaviour, kept under test
        t1 = "tok-" + uuid.uuid4().hex
        it._store_secret("sandbox", 7, t1, exp)
        r = row()
        ok("phase 1 stores the hash", r[2] == it.token_hash(t1) and len(r[2]) == 64)
        ok("phase 1 also stores the plaintext, for the previous release on LIVE", r[0] == t1)
        cur.execute("SELECT user_row_id FROM panel.user_secrets WHERE tenant_id='sandbox' AND invite=%s", (t1,))
        ok("the previous release's lookup (invite = token) opens a link minted here", cur.fetchone() == (7,))
        ok("the new lookup finds it", it._find_secret("sandbox", t1) == 7)
        ok("a wrong token finds nothing", it._find_secret("sandbox", t1 + "x") is None)
        ok("the token of another tenant finds nothing", it._find_secret("northwind", t1) is None)

        # two parallel uses: one wins
        res = []
        b2 = threading.Barrier(8)

        def use():
            b2.wait()
            res.append(it.consume(t1, "sandbox", 7))

        ths = [threading.Thread(target=use) for _ in range(8)]
        [t.start() for t in ths]
        [t.join() for t in ths]
        ok("8 parallel uses of one link: exactly one sets the password", res.count(True) == 1, res)
        ok("...and the row holds no token afterwards", row() == (None, None, None))

        # the previous release burns a link: invite + invite_exp NULL, hash untouched
        t2 = "tok-" + uuid.uuid4().hex
        it._store_secret("sandbox", 7, t2, exp)
        cur.execute("UPDATE panel.user_secrets SET invite=NULL, invite_exp=NULL WHERE tenant_id='sandbox'")
        c.commit()
        ok("a link the previous release used is dead here (hash without expiry)",
           it._find_secret("sandbox", t2) is None and not it.consume(t2, "sandbox", 7))

        # the previous release re-mints: overwrites invite+exp, leaves the older hash
        t3 = "tok-" + uuid.uuid4().hex
        it._store_secret("sandbox", 7, t3, exp)
        t4 = "tok-" + uuid.uuid4().hex
        cur.execute("UPDATE panel.user_secrets SET invite=%s, invite_exp=%s WHERE tenant_id='sandbox'", (t4, exp))
        c.commit()
        ok("a link superseded by the previous release stays dead here", it._find_secret("sandbox", t3) is None)
        ok("the link the previous release minted opens here", it._find_secret("sandbox", t4) == 7)
        ok("...and is used once", it.consume(t4, "sandbox", 7) and not it.consume(t4, "sandbox", 7))

        # the password goes in with the burn (review finding: not one after the other)
        t8 = "tok-" + uuid.uuid4().hex
        it._store_secret("sandbox", 7, t8, exp)
        ok("consume with a password: the link is burned and the hash written in one go",
           it.consume(t8, "sandbox", 7, password_hash="$2b$new")
           and row() == (None, None, None))
        cur.execute("SELECT password_hash FROM panel.user_secrets WHERE tenant_id='sandbox' AND user_row_id=7")
        ok("...the password is the new one", cur.fetchone() == ("$2b$new",))
        t9 = "tok-" + uuid.uuid4().hex
        it._store_secret("sandbox", 7, t9, exp)
        try:
            it.consume(t9, "sandbox", 7, password_hash=object())   # write fails
            failed = False
        except Exception:
            failed = True
        ok("a failing password write leaves the link usable", failed and it._find_secret("sandbox", t9) == 7)
        ok("...and it still works afterwards", it.consume(t9, "sandbox", 7, password_hash="$2b$x"))

        # expiry
        t5 = "tok-" + uuid.uuid4().hex
        it._store_secret("sandbox", 7, t5, int(time.time()) - 1)
        ok("an expired link finds nothing", it._find_secret("sandbox", t5) is None)

        # the data step for the chat, then phase 2
        t6 = "tok-" + uuid.uuid4().hex
        cur.execute("UPDATE panel.user_secrets SET invite=%s, invite_exp=%s, invite_hash=NULL "
                    "WHERE tenant_id='sandbox'", (t6, exp))
        c.commit()
        cur.execute("UPDATE panel.user_secrets SET invite_hash = encode(sha256(convert_to(invite,'UTF8')),'hex'), "
                    "invite = NULL WHERE invite IS NOT NULL")
        c.commit()
        ok("after the data step a link sent earlier still opens (by hash)", it._find_secret("sandbox", t6) == 7)
        ok("the data step's SQL hash equals the code's hash", row()[2] == it.token_hash(t6))
        it._WRITE_PLAINTEXT = False
        t7 = "tok-" + uuid.uuid4().hex
        it._store_secret("sandbox", 8, t7, exp)
        ok("phase 2 stores no plaintext", row(8)[0] is None and row(8)[2] == it.token_hash(t7))
        ok("phase 2 link opens and is used once",
           it._find_secret("sandbox", t7) == 8 and it.consume(t7, "sandbox", 8)
           and it._find_secret("sandbox", t7) is None)
        it._WRITE_PLAINTEXT = shipped
        c.close()
    finally:
        _stop_container(name)

print("%d passed, %d failed" % (PASS, FAIL))
sys.exit(1 if FAIL else 0)
