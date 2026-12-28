# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/mail_smtp.py -- T2360 (epic T719, self-hosted EDABLO): sending over the
# installation's own SMTP server, so that e-mail works without n8n or any other webhook.
#
# NOT a second mail path: backend/mailer.py is the only caller that sends. It decides who
# gets SMTP (a self-hosted installation with EDABLO_SMTP_HOST) and what an outcome means.
# This module only reads the settings and speaks the protocol.
#
# A leaf on purpose (standard library only): backend/integrations.py reads the settings
# from it, and the screenshot script and the tests import that without the panel.
#
# Every `reason` returned here is a sentence written in this file plus, at most, the SMTP
# code: it is shown to the owner, so no exception text and no server reply (both can
# carry the user name) is passed on.
import os
import re
import smtplib
import socket
import ssl
from email.message import EmailMessage
from email.policy import default as _POLICY
from email.utils import formatdate, make_msgid, parseaddr
from html import unescape

DELIVERED = "delivered"
PERMANENT = "permanent"
TRANSIENT = "transient"

STARTTLS, TLS, PLAIN = "starttls", "tls", "none"
_PORTS = {STARTTLS: 587, TLS: 465, PLAIN: 25}
TIMEOUT = 15
# T2641: the start of the reason when nobody can say whether the message left.
MAYBE_SENT = "the connection ended while the message was being sent"


def settings(environ=None):
    """None when EDABLO_SMTP_HOST is not set, otherwise
    {host, port, security, user, password, sender, problem}. `problem` is the NAME of the
    variable that keeps it from working ("" when the settings are usable). The parameter is
    called `environ` so that scripts/env_reads.py sees the variables read here."""
    environ = os.environ if environ is None else environ

    def v(name):
        return (environ.get(name) or "").strip()

    host = v("EDABLO_SMTP_HOST")
    if not host:
        return None
    security = v("EDABLO_SMTP_SECURITY").lower()
    port = v("EDABLO_SMTP_PORT")
    if not security:
        security = TLS if port == "465" else STARTTLS
    user = v("EDABLO_SMTP_USER")
    password = environ.get("EDABLO_SMTP_PASSWORD") or ""      # not stripped: it is the password
    sender = v("EDABLO_SMTP_FROM") or (user if "@" in user else "")
    problem = ""
    if security not in _PORTS:
        problem = "EDABLO_SMTP_SECURITY"
    elif port and not (port.isdigit() and 0 < int(port) < 65536):
        problem = "EDABLO_SMTP_PORT"
    elif "@" not in parseaddr(sender)[1]:
        problem = "EDABLO_SMTP_FROM"
    elif user and not password:
        problem = "EDABLO_SMTP_PASSWORD"
    elif user and security == PLAIN:
        problem = "EDABLO_SMTP_SECURITY"                   # never a password in clear text
    return {"host": host, "port": int(port) if port.isdigit() else _PORTS.get(security, 587),
            "security": security, "user": user, "password": password, "sender": sender,
            "problem": problem}


def _one_line(value):
    return " ".join(str(value or "").split())


_HIDDEN = re.compile(r"(?i)<(style|script)\b")
_HIDDEN_END = {"style": re.compile(r"(?i)</style>"), "script": re.compile(r"(?i)</script>")}


def _without_hidden(html):
    """The HTML without its style and script parts. A part that never ends stays."""
    out, pos, start, endless = [], 0, _HIDDEN.search(html), set()
    while start:
        tag, end = start.group(1).lower(), None
        if tag not in endless:
            end = _HIDDEN_END[tag].search(html, start.end())
        if end:
            out.append(html[pos:start.start()])
            pos = end.end()
        else:
            endless.add(tag)
        start = _HIDDEN.search(html, end.end() if end else start.end())
    return "".join(out) + html[pos:]


def _as_text(html):
    """A plain-text part for a message that only came as HTML."""
    s = _without_hidden(html)
    s = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h\d)>", "\n", s)
    last = s.rfind(">") + 1                       # after it there is no tag to remove
    s = unescape(re.sub(r"<[^>]+>", "", s[:last]) + s[last:])
    return re.sub(r"\n\s*\n+", "\n\n", s).strip()


def build(sender, recipient, subject, html="", text="", headers=None):
    name, address = parseaddr(sender)
    # T2641: a long link in a header must stay in one piece. With the usual line length Python
    # writes it as an encoded word, and mail programs then see no List-Unsubscribe.
    msg = EmailMessage(policy=_POLICY.clone(max_line_length=900) if headers else None)
    msg["From"] = sender if name else "edablo <%s>" % address
    msg["To"] = recipient
    msg["Subject"] = _one_line(subject) or "(no subject)"
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=address.rsplit("@", 1)[-1])
    for key, value in (headers or {}).items():
        msg[key] = _one_line(value)
    msg.set_content(text or _as_text(html) or " ")
    if html:
        msg.add_alternative(html, subtype="html")
    return msg


def _refusal(code, reply):
    """A refused RECIPIENT: for good only when it is about the address. 5.7.x is the
    server's policy (relaying denied, sender not allowed) -- a setting, not the address."""
    if int(code) >= 500 and b"5.7." not in (reply or b""):
        return PERMANENT, "the mail server rejected the address (SMTP %s)" % code
    return TRANSIENT, "the mail server did not accept the message for this address (SMTP %s)" % code


def send(cfg, recipient, subject, html="", text="", headers=None):
    """-> (DELIVERED | PERMANENT | TRANSIENT, reason). Never raises."""
    where = "%s:%s" % (cfg["host"], cfg["port"])
    if cfg["problem"]:
        return TRANSIENT, "SMTP is not set up completely: check %s in .env" % cfg["problem"]
    server, sending = None, False
    try:
        msg = build(cfg["sender"], recipient, subject, html=html, text=text, headers=headers)
        context = ssl.create_default_context()
        if cfg["security"] == TLS:
            server = smtplib.SMTP_SSL(cfg["host"], cfg["port"], timeout=TIMEOUT, context=context)
        else:
            server = smtplib.SMTP(cfg["host"], cfg["port"], timeout=TIMEOUT)
            if cfg["security"] == STARTTLS:
                server.starttls(context=context)
        if cfg["user"]:
            server.login(cfg["user"], cfg["password"])
        sending = True
        server.send_message(msg)
    except smtplib.SMTPRecipientsRefused as exc:
        code, reply = next(iter(exc.recipients.values()), (450, b""))
        return _refusal(code, reply)
    except smtplib.SMTPAuthenticationError as exc:
        return TRANSIENT, "the mail server refused the user name or password (SMTP %s)" % exc.smtp_code
    except smtplib.SMTPSenderRefused as exc:
        return TRANSIENT, "the mail server refused the sender address, EDABLO_SMTP_FROM (SMTP %s)" % exc.smtp_code
    except smtplib.SMTPNotSupportedError:
        return TRANSIENT, "%s does not offer this: check EDABLO_SMTP_SECURITY and EDABLO_SMTP_USER" % where
    except smtplib.SMTPResponseException as exc:
        return TRANSIENT, "the mail server answered with an error (SMTP %s)" % exc.smtp_code
    except ssl.SSLError:
        return TRANSIENT, "no secure connection with %s: check EDABLO_SMTP_SECURITY and EDABLO_SMTP_PORT" % where
    except (OSError, socket.timeout, smtplib.SMTPException):
        if sending:
            return TRANSIENT, "%s: %s" % (MAYBE_SENT, where)
        return TRANSIENT, "no answer from the mail server %s" % where
    except Exception as exc:
        # The contract is "never raises"; the class name alone, see the header.
        print("[mail_smtp] unexpected %s" % type(exc).__name__, flush=True)
        return TRANSIENT, "the message could not be sent (see the panel's log)"
    finally:
        if server is not None:
            try:
                server.quit()
            except Exception:  # silent-ok: the message is already settled; only the goodbye failed
                pass
    return DELIVERED, ""
