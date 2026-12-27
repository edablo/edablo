# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2641 -- the newsletter of edablo.com: who is on the list, and how an address gets on and off it.

Our own website only. Nothing here answers until every setting is there (`settings`), and
never in a self-hosted installation.

THE LIST is one Baserow table (fields: FIELDS). It is read through PostgreSQL, so that no
address stands in a URL and through it in a log, and written with a Baserow KEY that may
create, change and delete in this one table and nowhere else.

ON THE LIST only after the button behind the link in our mail. What a stranger can do with
somebody else's address: cause one mail in 24 hours, three in a row, then none for a week.
The counter for that is kept under a keyed fingerprint, not under the address.

A LINK carries a row number, a time and a signature over both AND the address in that row,
so it says nothing to whoever reads it and stops working with the row. NEWSLETTER_KEY signs
it: a new key ends every unsubscribe link in mails already sent.

An address never goes to the log: errors of the way to Baserow carry the status alone.
"""
import asyncio
import datetime
import hashlib
import hmac
import os
import time
from urllib.parse import urlsplit

from fastapi import HTTPException

from . import mailer
from .baserow_client import _DeadUserToken, _br_user_write
from .edablo_mode import is_self_hosted
from .observability.swallow import swallow
from .pg import pg_connect
from .tenant_context import _ROOT_DOMAIN

FIELDS = EMAIL, SIGNED_UP, CONFIRMED, CONSENT = "Email", "Signed up on", "Confirmed on", "Consent"
# What stands next to the button. A new wording gets a new version; the old ones stay.
CONSENT_TEXTS = {
    "2026-12-27": "Sign up for our newsletter. Only big news, a few times a year. "
                  "We'll ask you to confirm by email. Unsubscribe any time.",
}
CONSENT_VERSION = "2026-12-27"
WAIT_DAYS = 7
MAILS_IN_A_ROW = 3
SWEEP_S = 3600


class Unavailable(Exception):
    """Baserow did not do it. Carries a status, never an address."""


def _env(name):
    return (os.environ.get(name) or "").strip()


def settings():
    """Everything the newsletter needs, or None: then it does not exist."""
    if is_self_hosted():
        return None
    table, access, key = _env("NEWSLETTER_TABLE_ID"), _env("NEWSLETTER_BASEROW_TOKEN"), _env("NEWSLETTER_KEY")
    if not (table.isdigit() and access and len(key) >= 32 and mailer.newsletter_smtp()):
        return None
    return {"table": int(table), "token": access, "key": key.encode(),
            "url": (_env("NEWSLETTER_URL") or f"https://{_ROOT_DOMAIN}").rstrip("/"),
            "postal": _env("NEWSLETTER_POSTAL_ADDRESS").replace("\\n", "\n")}


def host(cfg):
    return (urlsplit(cfg["url"]).hostname or "").lower()


def clean(address):
    """The address as it is kept, or "" when it is none."""
    a = address.strip().lower() if isinstance(address, str) else ""
    return a if len(a) <= 254 and mailer.looks_like_email(a) else ""


# ── links ────────────────────────────────────────────────────────
def _mac(cfg, *parts):
    return hmac.new(cfg["key"], "\n".join(map(str, parts)).encode(), hashlib.sha256).hexdigest()[:32]


def token(cfg, purpose, row_id, address, now=None):
    stamp = int(time.time() if now is None else now)
    return f"{row_id}.{stamp}.{_mac(cfg, purpose, row_id, stamp, address)}"


def link(cfg, purpose, row_id, address):
    return f"{cfg['url']}/newsletter/{purpose}/{token(cfg, purpose, row_id, address)}"


def opened(cfg, purpose, raw):
    """The row a link belongs to, or None: gone, not ours, or (confirm) too old or used."""
    parts = raw.split(".") if len(raw) <= 80 and raw.isascii() else []
    if len(parts) != 3 or not (parts[0].isdigit() and parts[1].isdigit()) or int(parts[0]) >= 2 ** 31:
        return None
    row = one(cfg, int(parts[0]))
    if not row or not hmac.compare_digest(parts[2], _mac(cfg, purpose, parts[0], parts[1], row["email"])):
        return None
    if purpose == "confirm" and (row["confirmed"] or time.time() - int(parts[1]) > WAIT_DAYS * 86400):
        return None
    return row


# ── the table ────────────────────────────────────────────────────
_columns = {}


def _call(cfg, method, path, body=None):
    try:
        return _br_user_write(path, method, body, cfg["token"])
    except HTTPException as exc:
        if exc.status_code == 404 and method == "DELETE":
            return None                                # already gone, which is what was asked for
        raise Unavailable(f"{method}: HTTP {exc.status_code}") from None
    except _DeadUserToken:
        raise Unavailable(f"{method}: Baserow does not know the key") from None


def _cols(cfg):
    """The columns of FIELDS in PostgreSQL. A missing field is said by name."""
    got = _columns.get(cfg["table"])
    if not got:
        have = {f["name"]: f for f in _call(cfg, "GET", f"/api/database/fields/table/{cfg['table']}/")}
        missing = [name for name in FIELDS if name not in have]
        if missing:
            raise Unavailable("the table has no field " + ", ".join(missing))
        if have[EMAIL].get("type") != "text":          # another type may refuse an address, and a refused value is logged
            raise Unavailable(f"the field {EMAIL} must be of the type Single line text")
        got = _columns[cfg["table"]] = [f"field_{have[name]['id']}" for name in FIELDS]
    return got


def run(sql, args=(), rows=False):
    conn = pg_connect(connect_timeout=5)
    try:
        with conn, conn.cursor() as cur:
            cur.execute(sql, args)
            return cur.fetchall() if rows else (cur.fetchone() if cur.description else None)
    finally:
        conn.close()


def _read(cfg, where, args=()):
    email, signed, confirmed, _ = _cols(cfg)
    got = run(f"SELECT id, {email}, {signed}, {confirmed} FROM public.database_table_{cfg['table']} "
              f"WHERE NOT trashed AND {where.format(email=email, signed=signed, confirmed=confirmed)} ORDER BY id",
              args, rows=True)
    return [dict(zip(("id", "email", "signed", "confirmed"), r)) for r in got]


def one(cfg, row_id):
    return next(iter(_read(cfg, "id = %s", (row_id,))), None)


def confirmed(cfg):
    return _read(cfg, "{confirmed} IS NOT NULL")


def _path(cfg, row_id=None):
    return f"/api/database/rows/table/{cfg['table']}/{f'{row_id}/' if row_id else ''}?user_field_names=true"


def _now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def confirm(cfg, row):
    _call(cfg, "PATCH", _path(cfg, row["id"]), {CONFIRMED: _now()})


def remove(cfg, row):
    """Off the list. The counter goes too, so whoever changes their mind can sign up again."""
    _call(cfg, "DELETE", _path(cfg, row["id"]))
    run("DELETE FROM panel.newsletter_asks WHERE fingerprint = %s", (_fingerprint(cfg, row["email"]),))


# ── signing up ───────────────────────────────────────────────────
_DDL = """
CREATE SCHEMA IF NOT EXISTS panel;
CREATE TABLE IF NOT EXISTS panel.newsletter_asks (
    fingerprint text        PRIMARY KEY,
    mails       integer     NOT NULL,
    last_at     timestamptz NOT NULL
);
"""


def _fingerprint(cfg, address):
    return _mac(cfg, "address", address)


def _claim(cfg, address):
    """One statement decides who may write to this address now: of two sign-ups at the same
    moment one goes on, so there are never two rows or two mails."""
    return run("INSERT INTO panel.newsletter_asks AS a (fingerprint, mails, last_at) VALUES (%s, 1, now()) "
               "ON CONFLICT (fingerprint) DO UPDATE SET mails = a.mails + 1, last_at = now() "
               "WHERE a.last_at < now() - interval '24 hours' AND a.mails < %s RETURNING mails",
               (_fingerprint(cfg, address), MAILS_IN_A_ROW)) is not None


def ask(cfg, address):
    """After the visitor has their answer: write the row, send the mail with the link. A person
    who gets no mail because something here broke may try again at once."""
    again = False
    try:
        run(_DDL)
        if not _claim(cfg, address):
            return
        again = True
        rows = _read(cfg, "lower({email}) = %s", (address,))
        if any(r["confirmed"] for r in rows):
            again = False
            return
        cells = {EMAIL: address, SIGNED_UP: _now(), CONSENT: CONSENT_VERSION}
        row = _call(cfg, "PATCH" if rows else "POST", _path(cfg, rows[0]["id"] if rows else None), cells)
        outcome, reason = mailer.send_newsletter(address, **confirm_message(cfg, link(cfg, "confirm", row["id"], address)))
        again = outcome == mailer.TRANSIENT
        if outcome == mailer.PERMANENT:                # nobody there: nothing to wait for
            _call(cfg, "DELETE", _path(cfg, row["id"]))
        if outcome != mailer.DELIVERED:
            print(f"[newsletter] confirmation for row {row['id']}: {outcome}, {reason}", flush=True)
    except Exception:   # the visitor has been answered; the log and the error tracker have the reason
        swallow("newsletter.ask")
    if again:
        try:
            run("DELETE FROM panel.newsletter_asks WHERE fingerprint = %s", (_fingerprint(cfg, address),))
        except Exception:
            swallow("newsletter.ask.again")


def footer(cfg):
    return "edablo, https://edablo.com" + (f"\n{cfg['postal']}" if cfg["postal"] else "")


def confirm_message(cfg, url):
    return {"subject": "Please confirm: the edablo newsletter", "text": (
        "Hello,\n\n"
        "somebody, we hope it was you, entered this address on edablo.com to get our newsletter.\n\n"
        f"To confirm, open this page and press the button:\n{url}\n\n"
        f"The link works for {WAIT_DAYS} days. If it was not you, you don't have to do anything: "
        f"without the button we delete the address after {WAIT_DAYS} days.\n\n"
        f"{footer(cfg)}")}


# ── after 7 days ─────────────────────────────────────────────────
def sweep(cfg):
    """Addresses nobody confirmed. An hour later than the link ends, so the two never meet."""
    run(_DDL)
    old = _read(cfg, "{confirmed} IS NULL AND ({signed} IS NULL OR {signed} < now() - make_interval(days => %s, hours => 1))",
                (WAIT_DAYS,))
    for row in old:
        _call(cfg, "DELETE", _path(cfg, row["id"]))
    run("DELETE FROM panel.newsletter_asks WHERE last_at < now() - make_interval(days => %s)", (WAIT_DAYS,))
    return len(old)


async def loop():
    """Hourly. In both processes when both have the settings: deleting twice is harmless."""
    while True:
        try:
            cfg = settings()
            if cfg:
                gone = await asyncio.to_thread(sweep, cfg)
                if gone:
                    print(f"[newsletter] {gone} unconfirmed address(es) deleted", flush=True)
        except Exception:   # a broken pass must not end the loop
            swallow("newsletter.loop")
        await asyncio.sleep(SWEEP_S)
