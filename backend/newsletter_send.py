# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2641 -- sends one issue of the newsletter, from the command line, only after the maintainer's "ok".

  python3 -m backend.newsletter_send check                       table, fields and key, after setting it up
  python3 -m backend.newsletter_send test   FILE --to ADDRESS     one mail, to look at
  python3 -m backend.newsletter_send send   FILE --approved-by NAME
  python3 -m backend.newsletter_send status FILE

FILE is plain text, named after the issue (2027-01-news.txt): "Subject: ..." in the first line,
an empty line, the text. The unsubscribe link and our address are added.

NOBODY TWICE. A person is noted BEFORE the mail leaves. A run that stops goes on where it
stopped; where nobody can say whether the last mail left, it counts as sent. Only a mail the
server clearly did not take is tried again.
SLOWLY. One mail per person, PAUSE_S between two, at most PER_DAY in 24 hours, then it ends
and is started again the next day. Three failures in a row end it too.
It refuses without a test mail of exactly this text, without our postal address, and when the
text is not the one the first people already got.
"""
import argparse
import hashlib
import os
import re
import sys
import time
from html import escape

from . import mailer, newsletter as nl

PAUSE_S = 10
PER_DAY = 300
_DDL = """
CREATE SCHEMA IF NOT EXISTS panel;
CREATE TABLE IF NOT EXISTS panel.newsletter_issues (
    issue       text        PRIMARY KEY,
    digest      text        NOT NULL,
    tested_at   timestamptz NOT NULL,
    approved_by text
);
CREATE TABLE IF NOT EXISTS panel.newsletter_sent (
    issue  text        NOT NULL,
    row_id integer     NOT NULL,
    state  text        NOT NULL,      -- sending | sent | refused | retry
    reason text,
    at     timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (issue, row_id)
);
"""


class Refused(Exception):
    pass


def load(path):
    """(issue, subject, text) of a file."""
    issue = os.path.splitext(os.path.basename(path))[0]
    with open(path, encoding="utf-8") as handle:
        head, _, text = handle.read().replace("\r\n", "\n").partition("\n\n")
    m = re.fullmatch(r"Subject: *(\S.*)", head.strip())
    if not m or not text.strip():
        raise Refused("the file needs \"Subject: ...\" in the first line, an empty line and a text")
    return issue, m.group(1).strip(), text.strip()


def digest(cfg, subject, text):
    return hashlib.sha256("\n".join((subject, text, cfg["postal"])).encode()).hexdigest()


def _html(text):
    """Paragraphs and links of the plain text, nothing else: no picture, so nothing that reports back."""
    linked = re.sub(r"https?://[^\s<>\"]+[^\s<>\".,;:!?)]", lambda m: f'<a href="{m.group(0)}">{m.group(0)}</a>',
                    escape(text, quote=False))
    return ('<div style="font-family:Arial,Helvetica,sans-serif;font-size:15px;line-height:1.6;color:#374151;max-width:560px">'
            + "".join(f'<p style="margin:0 0 16px">{p}</p>'.replace("\n", "<br>") for p in re.split(r"\n\s*\n", linked)) + "</div>")


def message(cfg, subject, text, out):
    whole = (f"{text}\n\n--\nYou get this mail because you signed up on edablo.com and confirmed it.\n"
             f"Unsubscribe: {out}\n\n{nl.footer(cfg)}")
    return {"subject": subject, "text": whole, "html": _html(whole),
            "headers": {"List-Unsubscribe": f"<{out}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}}


def check(cfg):
    """Adds, changes and deletes one row of its own with the key: all it needs, and all it uses."""
    row = nl._call(cfg, "POST", nl._path(cfg), {nl.EMAIL: "setup-check@edablo.example", nl.SIGNED_UP: nl._now(), nl.CONSENT: "check"})
    try:
        nl._cols(cfg)
        if not nl.one(cfg, row["id"]):
            raise Refused("the new row is not in the database this panel reads")
        nl.confirm(cfg, row)
        if not nl.one(cfg, row["id"])["confirmed"]:
            raise Refused(f"{nl.CONFIRMED} was not written")
    finally:
        nl._call(cfg, "DELETE", nl._path(cfg, row["id"]))
    if nl.one(cfg, row["id"]):
        raise Refused("the row is still there after deleting it")
    return ("table, fields and key: ok. Postal address: " + ("set" if cfg["postal"] else "MISSING, sending refuses until it is set"))


def test(cfg, path, to):
    issue, subject, text = load(path)
    address = nl.clean(to)
    if not address:
        raise Refused("--to is not an e-mail address")
    # Row 0 does not exist: the link opens the real page, which says that the address is not on the list.
    outcome, reason = mailer.send_newsletter(address, **message(cfg, subject, text, nl.link(cfg, "unsubscribe", 0, address)))
    if outcome != mailer.DELIVERED:
        raise Refused(f"the test mail did not leave: {reason}")
    nl.run(_DDL)
    nl.run("INSERT INTO panel.newsletter_issues AS i (issue, digest, tested_at) VALUES (%s, %s, now()) ON CONFLICT (issue) "
           "DO UPDATE SET digest = EXCLUDED.digest, tested_at = now() "
           "WHERE NOT EXISTS (SELECT 1 FROM panel.newsletter_sent s WHERE s.issue = i.issue)",
           (issue, digest(cfg, subject, text)))
    return issue


def _claim(issue, row_id):
    return nl.run("INSERT INTO panel.newsletter_sent AS s (issue, row_id, state) VALUES (%s, %s, 'sending') "
                  "ON CONFLICT (issue, row_id) DO UPDATE SET state = 'sending', reason = NULL, at = now() "
                  "WHERE s.state = 'retry' RETURNING row_id", (issue, row_id)) is not None


def _today():
    return nl.run("SELECT count(*) FROM panel.newsletter_sent WHERE state <> 'retry' AND at > now() - interval '24 hours'")[0]


def _deliver(cfg, issue, subject, text, row):
    """One person -> "sent", "refused", "retry", or "unknown" (noted as sending, never tried again)."""
    outcome, reason = mailer.send_newsletter(
        row["email"], **message(cfg, subject, text, nl.link(cfg, "unsubscribe", row["id"], row["email"])))
    if mailer.may_have_left(outcome, reason):
        return "unknown"
    state = {mailer.DELIVERED: "sent", mailer.PERMANENT: "refused"}.get(outcome, "retry")
    nl.run("UPDATE panel.newsletter_sent SET state = %s, reason = %s, at = now() WHERE issue = %s AND row_id = %s",
           (state, reason or None, issue, row["id"]))
    return state


def send(cfg, path, approved_by, pause=PAUSE_S, per_day=PER_DAY, say=print):
    """-> True when nobody is left."""
    issue, subject, text = load(path)
    if not cfg["postal"]:
        raise Refused("NEWSLETTER_POSTAL_ADDRESS is empty: such a mail must name the sender's company and postal address")
    if not (approved_by or "").strip():
        raise Refused("--approved-by is missing: who said ok to this text")
    nl.run(_DDL)
    known = nl.run("SELECT digest FROM panel.newsletter_issues WHERE issue = %s", (issue,))
    if not known or known[0] != digest(cfg, subject, text):
        raise Refused("no test mail of exactly this text: run `test` first")
    nl.run("UPDATE panel.newsletter_issues SET approved_by = %s WHERE issue = %s", (approved_by.strip(), issue))
    failures = 0
    for listed in nl.confirmed(cfg):
        if _today() >= per_day:
            say(f"{per_day} mails in 24 hours: enough for today. Start it again tomorrow, it goes on from here.")
            return False
        if not _claim(issue, listed["id"]):
            continue
        row = nl.one(cfg, listed["id"])                       # unsubscribed since the start?
        if not row or not row["confirmed"]:
            nl.run("DELETE FROM panel.newsletter_sent WHERE issue = %s AND row_id = %s", (issue, listed["id"]))
            continue
        state = _deliver(cfg, issue, subject, text, row)
        failures = 0 if state in ("sent", "refused") else failures + 1
        if failures == 3:
            say("three failures in a row: stopped. Look at `status`, then start it again.")
            return False
        time.sleep(pause)
    return not nl.run("SELECT 1 FROM panel.newsletter_sent WHERE issue = %s AND state = 'retry' LIMIT 1", (issue,))


def status(path):
    issue = load(path)[0]
    nl.run(_DDL)
    words = {"sent": "sent", "refused": "refused by the mail server (row numbers of the table)",
             "retry": "not taken, tried again by the next `send`", "sending": "unknown whether they left, never tried again"}
    lines = [f"{issue}:"]
    for state, n, rows, reasons in nl.run(
            "SELECT state, count(*), array_agg(row_id ORDER BY row_id), array_agg(DISTINCT reason) "
            "FROM panel.newsletter_sent WHERE issue = %s GROUP BY state ORDER BY state DESC", (issue,), rows=True):
        extra = "" if state == "sent" else f"  rows {rows}  {[r for r in reasons if r] or ''}"
        lines.append(f"  {n}  {words.get(state, state)}{extra}")
    return "\n".join(lines if len(lines) > 1 else lines + ["  nobody yet"])


def main(argv=None):
    ap = argparse.ArgumentParser(prog="newsletter_send", description="Sends one issue of the edablo newsletter.")
    ap.add_argument("what", choices=("check", "test", "send", "status"))
    ap.add_argument("file", nargs="?", default="")
    ap.add_argument("--to", default="")
    ap.add_argument("--approved-by", default="")
    ap.add_argument("--pause", type=float, default=PAUSE_S)
    ap.add_argument("--per-day", type=int, default=PER_DAY)
    a = ap.parse_args(argv)
    cfg = nl.settings()
    try:
        if not cfg:
            raise Refused("the newsletter is not set up here (NEWSLETTER_* in .env)")
        if a.what == "check":
            print(check(cfg))
            return 0
        if not a.file:
            raise Refused("which file?")
        if a.what == "test":
            print(f"test mail of {test(cfg, a.file, a.to)} sent")
        elif a.what == "send":
            done = send(cfg, a.file, a.approved_by, a.pause, a.per_day)
            print(status(a.file))
            return 0 if done else 3
        else:
            print(status(a.file))
    except (Refused, nl.Unavailable, OSError) as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
