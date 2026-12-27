#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2360: one mail layer -- SMTP when a self-hosted installation has it, else the webhook,
else "mail is not set up"; our own servers keep the webhook whatever their .env says.

A small SMTP server runs in a thread; no network and no database.

Run: python3 backend/scripts/test_mail_smtp.py"""
import email
import os
import socket
import sys
import threading
from contextlib import contextmanager
from email import policy

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from backend import integrations, mail_smtp, mailer  # noqa: E402

failed = 0


def check(what, ok, detail=""):
    global failed
    print("%s  %s%s" % ("PASS" if ok else "FAIL", what, "" if ok else "\n      " + str(detail)))
    failed += 0 if ok else 1


MAILBOX = []   # (mail from, rcpt, message)


def serve(conn):
    f = conn.makefile("rwb")

    def say(line):
        f.write((line + "\r\n").encode())
        f.flush()

    say("220 test ESMTP")
    sender, rcpt = "", ""
    while True:
        line = f.readline().decode("utf-8", "replace").rstrip("\r\n")
        cmd = line.split(" ", 1)[0].upper()
        if not line or cmd == "QUIT":
            say("221 bye")
            break
        if cmd == "EHLO":
            say("250-test")
            say("250 AUTH PLAIN LOGIN")
        elif cmd == "MAIL":
            sender = line
            say("250 ok")
        elif cmd == "RCPT":
            rcpt = line
            say("550 5.1.1 no such user" if "nobody@" in line else
                "550 5.7.1 relaying denied" if "relay@" in line else
                "451 4.3.0 try later" if "later@" in line else "250 ok")
        elif cmd == "DATA":
            if "drop@" in rcpt:
                break
            say("354 go")
            body = []
            while True:
                row = f.readline()
                if row in (b".\r\n", b""):
                    break
                body.append(row[1:] if row.startswith(b"..") else row)
            RAW.append(b"".join(body))
            MAILBOX.append((sender, rcpt, email.message_from_bytes(b"".join(body), policy=policy.default)))
            say("250 queued")
        else:
            say("250 ok")
    conn.close()


server = socket.socket()
server.bind(("127.0.0.1", 0))
server.listen(20)


def accept():
    while True:
        c, _ = server.accept()
        threading.Thread(target=serve, args=(c,), daemon=True).start()


threading.Thread(target=accept, daemon=True).start()
PORT = str(server.getsockname()[1])

NAMES = ("EDABLO_SELF_HOSTED", "EDABLO_MODE", "EDABLO_SMTP_HOST", "EDABLO_SMTP_PORT", "EDABLO_SMTP_SECURITY",
         "EDABLO_SMTP_USER", "EDABLO_SMTP_PASSWORD", "EDABLO_SMTP_FROM", "EDABLO_MAIL_WEBHOOK_URL",
         "AUTOMATION_ALERT_WEBHOOK_URL", "N8N_WEBHOOK_HOSTS", "N8N_WEBHOOK_SECRET", "EDABLO_PUBLIC_URL",
         "NEWSLETTER_SMTP_HOST", "NEWSLETTER_SMTP_PORT", "NEWSLETTER_SMTP_SECURITY", "NEWSLETTER_SMTP_USER",
         "NEWSLETTER_SMTP_PASSWORD", "NEWSLETTER_SMTP_FROM", "NEWSLETTER_REPLY_TO")


@contextmanager
def env(**values):
    old = {n: os.environ.pop(n, None) for n in NAMES}
    os.environ.update(values)
    try:
        yield
    finally:
        for n in NAMES:
            os.environ.pop(n, None)
            if old[n] is not None:
                os.environ[n] = old[n]


SMTP = {"EDABLO_SMTP_HOST": "127.0.0.1", "EDABLO_SMTP_PORT": PORT, "EDABLO_SMTP_SECURITY": "none",
        "EDABLO_SMTP_FROM": "edablo <panel@example.com>"}
OWN = dict(SMTP, EDABLO_SELF_HOSTED="1")
HOOK = "https://n8n.example.com/webhook/mail"

posted = []
RAW = []


class _Answer:
    status_code, text = 200, '{"delivered": true}'


REDIRECTS = []   # T2405: the webhook carries X-EDABLO-Secret, so it must never follow a redirect
mailer.requests.post = lambda url, json=None, headers=None, timeout=None, allow_redirects=True: (
    REDIRECTS.append(allow_redirects) or posted.append((url, json)) or _Answer())

with env(**OWN, EDABLO_MAIL_WEBHOOK_URL=HOOK):
    out = mailer.deliver("anna@example.com", "Zażółć\ngęślą", html="<p>Hello <b>Anna</b></p>", text="Hello Anna")
    check("self-hosted: SMTP wins over the webhook", out == (mailer.DELIVERED, "") and len(MAILBOX) == 1 and not posted, out)
    msg = MAILBOX[-1][2]
    check("sender, recipient, one-line subject, id and date",
          msg["From"] == "edablo <panel@example.com>" and msg["To"] == "anna@example.com"
          and msg["Subject"] == "Zażółć gęślą" and msg["Message-ID"] and msg["Date"], msg.items())
    check("plain text and HTML",
          msg.get_body(("plain",)).get_content().strip() == "Hello Anna"
          and "<b>Anna</b>" in msg.get_body(("html",)).get_content())
    mailer.deliver("anna@example.com", "s", html="<p>One</p><p>Two &amp; three</p>")
    check("HTML only gets a text part", MAILBOX[-1][2].get_body(("plain",)).get_content().split() == ["One", "Two", "&", "three"])
    check("an unknown mailbox is for good", mailer.deliver("nobody@example.com", "s", text="x")[0] == mailer.PERMANENT)
    check("a policy refusal is not the address's fault", mailer.deliver("relay@example.com", "s", text="x")[0] == mailer.TRANSIENT)
    check("a 4xx is retried", mailer.deliver("later@example.com", "s", text="x")[0] == mailer.TRANSIENT)
    before = len(MAILBOX)
    check("garbage never reaches the server", mailer.deliver("x@y", "s")[0] == mailer.PERMANENT and len(MAILBOX) == before)
    out = mailer.deliver_payload({"kind": "automation_failed", "recipient": "anna@example.com", "workflow_name": "Reminders",
                                  "message": "boom", "failed_node": {"label": "Send"}})
    msg = MAILBOX[-1][2]
    body = msg.get_body(("plain",)).get_content()
    check("the automation alert is written here", out[0] == mailer.DELIVERED and "Reminders" in msg["Subject"]
          and "boom" in body and "Step: Send" in body, body)
    check("invitations use it", mailer.send_email("anna@example.com", "s", text="x") is True and mailer.configured())

with env(**OWN, N8N_WEBHOOK_HOSTS="n8n.example.com"):
    posted.clear()
    mailer.deliver_payload({"recipient": "anna@example.com"}, url="https://n8n.example.com/webhook/alerts")
    check("a webhook the caller names stays a webhook, also when SMTP is set", [u for u, _ in posted] == ["https://n8n.example.com/webhook/alerts"], posted)

# T2641: the newsletter's own mailbox, on our servers, beside the webhook.
NEWS = {n.replace("EDABLO_", "NEWSLETTER_", 1): v for n, v in SMTP.items()}
with env(**NEWS, EDABLO_MAIL_WEBHOOK_URL=HOOK, N8N_WEBHOOK_HOSTS="n8n.example.com"):
    posted.clear()
    out_url = "https://news.example.com/newsletter/unsubscribe/123456.1798364000." + "a" * 32
    out = mailer.send_newsletter("anna@example.com", "News", "Hello", html="<p>Hello</p>", headers={"List-Unsubscribe": "<%s>" % out_url})
    check("newsletter: over its own SMTP, not the webhook", out == (mailer.DELIVERED, "") and not posted, (out, posted))
    check("newsletter: List-Unsubscribe is one readable line on the wire", b"\nList-Unsubscribe: <%s>\r\n" % out_url.encode() in RAW[-1], RAW[-1][:600])
    check("newsletter: no usual mail goes that way", mailer.deliver("anna@example.com", "s", text="x")[0] == mailer.DELIVERED and len(posted) == 1)
    out = mailer.send_newsletter("drop@example.com", "News", "Hello")
    check("newsletter: a line that drops while sending may have left", mailer.may_have_left(*out), out)
    out = mailer.send_newsletter("later@example.com", "News", "Hello")
    check("newsletter: a clear 'not now' has not", out[0] == mailer.TRANSIENT and not mailer.may_have_left(*out), out)
with env(**{**NEWS, "NEWSLETTER_SMTP_PORT": "1"}):
    out = mailer.send_newsletter("anna@example.com", "News", "Hello")
    check("newsletter: a server that is not there has not", out[0] == mailer.TRANSIENT and not mailer.may_have_left(*out), out)
with env(**SMTP):
    check("newsletter: without its own settings it has no mailbox", mailer.newsletter_smtp() is None)

# Our servers: no EDABLO_SELF_HOSTED, EDABLO_MODE unset or multi.
for mode in ({}, {"EDABLO_MODE": "multi"}):
    with env(**SMTP, **mode, EDABLO_MAIL_WEBHOOK_URL=HOOK, N8N_WEBHOOK_HOSTS="n8n.example.com"):
        posted.clear()
        before = len(MAILBOX)
        out = mailer.deliver("anna@example.com", "s", text="x")
        check("ours %s: the webhook, the same payload, never SMTP" % (mode or "(unset)"),
              out[0] == mailer.DELIVERED and len(MAILBOX) == before
              and posted == [(HOOK, {"recipient": "anna@example.com", "subject": "s", "text": "x"})], posted)
with env(**SMTP):
    out = mailer.deliver("anna@example.com", "s", text="x")
    check("ours without a webhook: the same answer as before, SMTP or not",
          out == (mailer.TRANSIENT, "no mail webhook configured (EDABLO_MAIL_WEBHOOK_URL / AUTOMATION_ALERT_WEBHOOK_URL)")
          and not mailer.configured(), out)

with env(EDABLO_SELF_HOSTED="1"):
    out = mailer.deliver("anna@example.com", "s", text="x")
    check("nothing set: 'mail is not set up'", out[0] == mailer.TRANSIENT and "mail is not set up" in out[1]
          and not mailer.configured(), out)
with env(EDABLO_SELF_HOSTED="1", EDABLO_MAIL_WEBHOOK_URL=HOOK):
    posted.clear()
    check("webhook only: as before", mailer.deliver("anna@example.com", "s")[0] == mailer.DELIVERED and len(posted) == 1)


def cfg(**values):
    return mail_smtp.settings(dict({"EDABLO_SMTP_HOST": "h", "EDABLO_SMTP_FROM": "a@example.org"}, **values))


check("no host, no SMTP", mail_smtp.settings({}) is None)
check("default: 587 and STARTTLS", (cfg()["port"], cfg()["security"]) == (587, "starttls"))
check("465 means TLS", cfg(EDABLO_SMTP_PORT="465")["security"] == "tls" and cfg(EDABLO_SMTP_SECURITY="tls")["port"] == 465)
check("the sender defaults to the user", mail_smtp.settings({"EDABLO_SMTP_HOST": "h", "EDABLO_SMTP_USER": "u@example.org",
      "EDABLO_SMTP_PASSWORD": "p"})["sender"] == "u@example.org")
for values, name in (({"EDABLO_SMTP_SECURITY": "ssl3"}, "EDABLO_SMTP_SECURITY"),
                     ({"EDABLO_SMTP_PORT": "x"}, "EDABLO_SMTP_PORT"),
                     ({"EDABLO_SMTP_FROM": "nobody"}, "EDABLO_SMTP_FROM"),
                     ({"EDABLO_SMTP_USER": "u"}, "EDABLO_SMTP_PASSWORD"),
                     ({"EDABLO_SMTP_USER": "u", "EDABLO_SMTP_PASSWORD": "p", "EDABLO_SMTP_SECURITY": "none"}, "EDABLO_SMTP_SECURITY")):
    check("incomplete: %s is named" % name, cfg(**values)["problem"] == name, cfg(**values))

# STARTTLS asked of a server without it: no message and no password goes out.
before = len(MAILBOX)
out = mail_smtp.send(cfg(EDABLO_SMTP_HOST="127.0.0.1", EDABLO_SMTP_PORT=PORT, EDABLO_SMTP_USER="u",
                         EDABLO_SMTP_PASSWORD="SECRET-pw"), "a@example.com", "s", text="x")
check("no STARTTLS -> nothing sent", out[0] == mailer.TRANSIENT and len(MAILBOX) == before and "SECRET" not in out[1], out)
out = mail_smtp.send(cfg(EDABLO_SMTP_HOST="127.0.0.1", EDABLO_SMTP_PORT="1", EDABLO_SMTP_SECURITY="none"), "a@example.com", "s")
check("no server -> retried, says where", out[0] == mailer.TRANSIENT and "127.0.0.1:1" in out[1], out)


def row(values):
    return next(i for i in integrations.status(values) if i["id"] == "mail")


full = {"EDABLO_SMTP_HOST": "smtp.example.com", "EDABLO_SMTP_USER": "u@example.com",
        "EDABLO_SMTP_PASSWORD": "SECRET-pw", "EDABLO_PUBLIC_URL": "https://p.example.com"}
got = row(dict(full, EDABLO_MAIL_WEBHOOK_URL=HOOK))
check("screen: SMTP first, no password in the answer",
      got["state"] == "on" and got["using"] == "SMTP smtp.example.com:587" and got["testable"] and "SECRET" not in str(got), got)
got = row({"EDABLO_SMTP_HOST": "smtp.example.com", "EDABLO_MAIL_WEBHOOK_URL": HOOK})
check("screen: half-set SMTP is incomplete, not silently the webhook",
      got["state"] == "partial" and got["missing"] == ["EDABLO_SMTP_FROM"] and not got["testable"], got)
check("screen: nothing set", row({})["state"] == "off" and row({})["missing"] == ["EDABLO_SMTP_HOST"])
check("screen: the webhook", row({"EDABLO_MAIL_WEBHOOK_URL": HOOK, "EDABLO_PUBLIC_URL": "https://p"})["using"] == "webhook n8n.example.com")
check("T2405: the mail webhook never follows a redirect (it carries X-EDABLO-Secret)",
      REDIRECTS and all(r is False for r in REDIRECTS), REDIRECTS)

print("\n%s" % ("%d FAILED" % failed if failed else "all passed"))
sys.exit(1 if failed else 0)
