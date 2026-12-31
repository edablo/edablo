# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/mailer.py — the ONE outbound e-mail producer of the platform (T35).
#
# A SELF-HOSTED installation (T2360) may send over its own SMTP server instead:
# EDABLO_SMTP_HOST set -> backend/mail_smtp.py; else the webhook below; else nothing
# is sent and the reason says that mail is not set up. The vendor's own platform always
# uses the webhook. Delivery there goes through the n8n workflow "EDABLO send email"
# (built in T21-S9): a generic webhook `{recipient, subject, text|html}` that fronts the
# external SMTP account and sends as "EDABLO <noreply@example.com>". Same wire pattern as
# router_actions / automation_alert_scan: host allowlist (N8N_WEBHOOK_HOSTS) plus
# the shared `X-EDABLO-Secret` header (N8N_WEBHOOK_SECRET, present in the .env of all
# three trees). NEVER add a second sender beside this file.
#
# Links are built from the tenant REGISTRY (subdomain + root domain), not from the
# request Host: an owner working on the DEV host must still mail a link that points
# at the tenant's real workspace. Invite/reset tokens live in panel.user_secrets,
# which DEV and LIVE share, so such a link resolves on either build.

import json
import logging
import os
import re
from urllib.parse import urlparse

import requests
from .public_errors import error_kind   # T2513
from . import mail_smtp
from .mail_texts import DEFAULT_LANG, TEXTS, mail_lang
from .outbound_http import secret_headers, webhook_hosts   # T2443
from .webhook_address import AddressRefused, read_address
from .observability.swallow import swallow

_TIMEOUT = 15

# Delivery outcomes -- the wire contract with the n8n workflow that fronts SMTP.
# It answers 200 {delivered:true} on a send, 200 {delivered:false, permanent:true,
# reason} when the relay rejected the address for good (5.x.x -- bad domain, unknown
# mailbox), and still fails with 500 for anything retryable. Callers that keep a
# watermark MUST advance it on PERMANENT: retrying a hard bounce is an endless loop
# that also freezes every later message queued behind it (T1059).
DELIVERED = "delivered"
PERMANENT = "permanent"
TRANSIENT = "transient"

# Syntax gate only -- says nothing about whether the domain resolves (that verdict
# belongs to the relay), but keeps obvious garbage from costing an SMTP round trip.
_EMAIL_RE = re.compile(
    r"^[^@\s,;<>]+@[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?"
    r"(\.[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?)+$")


def looks_like_email(addr) -> bool:
    a = str(addr or "").strip()
    return bool(a) and len(a) <= 320 and bool(_EMAIL_RE.match(a))


def classify_response(status_code: int, body: str):
    """One webhook answer -> (outcome, reason). Pure, so the regression test can pin it
    without a network. Anything unrecognised is TRANSIENT on purpose: a needless retry
    costs one cycle, a wrongly dropped alert costs the alert."""
    try:
        data = json.loads(body or "")
    except Exception:
        data = {}
    if not isinstance(data, dict):
        data = {}
    reason = str(data.get("reason") or "")[:300]
    if data.get("permanent"):
        return PERMANENT, reason or "recipient permanently rejected"
    if int(status_code or 0) >= 400:
        # T2719: the answer's text is for the operator's log, not for whoever asked to send.
        logging.getLogger("edablo.mailer").warning("mail webhook returned %s: %s", status_code, (body or "")[:200])
        return TRANSIENT, f"webhook returned {status_code}"
    if data.get("delivered") is False:
        return TRANSIENT, reason or "webhook reported no delivery"
    return DELIVERED, ""


def smtp_settings():
    """The SMTP server this installation sends through, or None (then: the webhook).
    Self-hosted only: our own servers keep their one n8n channel whatever their .env says."""
    from .edablo_mode import is_self_hosted
    return mail_smtp.settings() if is_self_hosted() else None


def configured() -> bool:
    """Can this installation send mail at all (T2357)."""
    return bool(smtp_settings() or _webhook_url())


_WEBHOOK_ENVS = ("EDABLO_MAIL_WEBHOOK_URL", "AUTOMATION_ALERT_WEBHOOK_URL")


def _webhook_url() -> str:
    """The generic "EDABLO send email" webhook. AUTOMATION_ALERT_WEBHOOK_URL is the
    key that already carries it in every tree (the alert payload is just one shape
    the same workflow accepts); EDABLO_MAIL_WEBHOOK_URL overrides it if ever split."""
    for k in _WEBHOOK_ENVS:
        v = (os.getenv(k) or "").strip()
        if v:
            return v
    return ""


def mail_off() -> dict:
    """T2360: tells the invite window that nothing CAN be mailed, so the owner is not left
    guessing why. Self-hosted only; our own servers answer as before."""
    from .edablo_mode import is_self_hosted
    return {"mailOff": True} if is_self_hosted() and not configured() else {}


_allowed_hosts = webhook_hosts   # T2443: one list, outbound_http


def smtp_words(payload) -> dict:
    """{subject, html, text} of a payload sent over SMTP. A payload that is data only
    (the automation alert: the n8n workflow writes its sentences) gets them here."""
    p = payload or {}
    subject, html, text = p.get("subject"), p.get("html") or "", p.get("text") or ""
    if p.get("kind") == "automation_failed" and not (html or text):
        name = p.get("workflow_name")
        subject = subject or "edablo: the automation \"%s\" failed" % name
        text = "The automation \"%s\" failed.\n\nStarted: %s\n" % (name, p.get("started_on") or "?")
        node = p.get("failed_node") or {}
        if node.get("label") or node.get("type"):
            text += "Step: %s\n" % (node.get("label") or node.get("type"))
        if p.get("message"):
            text += "Error: %s\n" % p["message"]
    return {"subject": subject, "html": html, "text": text}


def deliver_payload(payload: dict, url: str = "", secret: str = "",
                    timeout: int = 0, needs_recipient: bool = True):
    """Send one message and classify the answer: over SMTP when this installation has it
    and the caller named no webhook of its own, otherwise POST it to the mail webhook.

    -> (DELIVERED | PERMANENT | TRANSIENT, reason). Never raises. This is the ONLY
    place that decides what a failed delivery MEANS, so the alert scan, the CI alert
    and the GlitchTip bridge cannot drift apart on it (T1059)."""
    # needs_recipient=False: a webhook whose target is fixed by the workflow
    # itself (the usage alert -> one Telegram channel), not a mail -- there is
    # no address to validate, and refusing on "" dropped every such alert (T723).
    to = str((payload or {}).get("recipient") or "").strip()
    if needs_recipient and not looks_like_email(to):
        return PERMANENT, f"invalid recipient address: {to!r}"
    smtp = smtp_settings() if needs_recipient and not url else None
    if smtp:
        return mail_smtp.send(smtp, to, **smtp_words(payload))
    url = (url or _webhook_url()).strip()
    if not url:
        from .edablo_mode import is_self_hosted
        if is_self_hosted():
            return TRANSIENT, "mail is not set up (EDABLO_SMTP_HOST or EDABLO_MAIL_WEBHOOK_URL in .env)"
        return TRANSIENT, ("no mail webhook configured (EDABLO_MAIL_WEBHOOK_URL / "
                           "AUTOMATION_ALERT_WEBHOOK_URL)")
    own = url == _webhook_url()
    try:
        host, _path, url = read_address(url, operator=True)   # T2671
    except AddressRefused as exc:
        return TRANSIENT, "the mail webhook address " + str(exc)
    # T2357: self-hosted, the mail webhook comes from the operator's own .env, so naming its
    # host a second time in N8N_WEBHOOK_HOSTS would guard nothing and fail silently if forgotten.
    from .edablo_mode import is_self_hosted
    if host not in _allowed_hosts() and not (is_self_hosted() and own):
        return TRANSIENT, f"webhook host {host!r} not in N8N_WEBHOOK_HOSTS"
    headers = secret_headers(url, secret, {"Content-Type": "application/json"}, own_url=True)   # T2443; host checked above
    try:
        # T2405: no redirects -- requests keeps X-EDABLO-Secret across hosts.
        r = requests.post(url, json=payload, headers=headers,
                          timeout=timeout or _TIMEOUT, allow_redirects=False)
    except requests.RequestException as exc:
        logging.getLogger("edablo.mailer").warning("mail webhook: %s", exc)
        return TRANSIENT, "POST failed: " + error_kind(exc)
    except Exception:
        # T1300: "never raises" is this function's contract (a mail hiccup must not
        # fail the operation that sent it), so the catch stays total -- but a
        # failure that is NOT the network (a payload requests cannot serialise, a
        # code defect) is not a transient bounce either. It is logged loudly and
        # still reported as TRANSIENT, so the caller's retry policy is unchanged
        # while GlitchTip sees the real cause instead of an endless "POST failed".
        swallow("mailer.deliver_payload", host=host)
        return TRANSIENT, "POST failed (unexpected)"
    return classify_response(r.status_code, r.text or "")


def deliver(recipient: str, subject: str, html: str = "", text: str = "",
            url: str = "", secret: str = "", timeout: int = 0):
    """deliver_payload() for the generic {recipient, subject, html, text} shape."""
    payload = {"recipient": (recipient or "").strip(),
               "subject": subject or "(no subject)"}
    if html:
        payload["html"] = html
    if text:
        payload["text"] = text
    return deliver_payload(payload, url=url, secret=secret, timeout=timeout)


def send_email(recipient: str, subject: str, html: str = "", text: str = "") -> bool:
    """Boolean facade for callers that only need "did it go out" (invite, reset).
    Best-effort: NEVER raises -- a mail hiccup must not fail user creation, the owner
    can always fall back to copying the link. A permanent rejection reads as False
    here too; callers that keep a watermark must use deliver() and branch on
    PERMANENT, or they will retry a hard bounce forever."""
    outcome, reason = deliver(recipient, subject, html=html, text=text)
    if outcome != DELIVERED:
        print(f"[mailer] {outcome} for {recipient!r}: {reason}", flush=True)
    return outcome == DELIVERED


# ── the newsletter of edablo.com (T2641) ─────────────────────────────────────
_NEWSLETTER_SMTP = ("NEWSLETTER_SMTP_HOST", "NEWSLETTER_SMTP_PORT", "NEWSLETTER_SMTP_SECURITY",
                    "NEWSLETTER_SMTP_USER", "NEWSLETTER_SMTP_PASSWORD", "NEWSLETTER_SMTP_FROM")


def newsletter_smtp():
    """The mailbox the newsletter goes out from, or None. Its own, over SMTP: the webhook drops
    List-Unsubscribe, and sign-in mails must not share their daily quota with a mailing."""
    cfg = mail_smtp.settings({n.replace("NEWSLETTER_", "EDABLO_", 1): os.environ.get(n, "") for n in _NEWSLETTER_SMTP})
    return cfg if cfg and not cfg["problem"] else None


def send_newsletter(recipient, subject, text, html="", headers=None):
    """One mail to one person -> (outcome, reason), like deliver_payload."""
    to, cfg = str(recipient or "").strip(), newsletter_smtp()
    if not looks_like_email(to):
        return PERMANENT, "invalid recipient address"
    if not cfg:
        return TRANSIENT, "the newsletter has no mailbox (NEWSLETTER_SMTP_* in .env)"
    return mail_smtp.send(cfg, to, subject, html=html, text=text,
                          headers={"Reply-To": os.environ.get("NEWSLETTER_REPLY_TO") or cfg["sender"], **(headers or {})})


def may_have_left(outcome, reason) -> bool:
    """A failure after which sending again could write to the person twice."""
    return outcome == TRANSIENT and str(reason).startswith(mail_smtp.MAYBE_SENT)


# ── links ────────────────────────────────────────────────────────────────────
def panel_base_url(tenant_id: str) -> str:
    """https://<subdomain>.<root-domain> for a tenant, or "" when the registry has
    no subdomain for it (then there is no host we could honestly link to)."""
    from .tenant_manager import get_tenant
    from .tenant_context import _ROOT_DOMAIN
    from .edablo_mode import is_self_hosted
    from .edablo_mode import is_single
    public = (os.getenv("EDABLO_PUBLIC_URL") or "").strip().rstrip("/")
    if is_single():
        # T2340: a self-hosted installation is not <subdomain>.<root-domain>; its
        # address is whatever the owner put in EDABLO_PUBLIC_URL. Unset -> "" ->
        # no link can honestly be built (same contract as a missing subdomain).
        return public
    t = get_tenant((tenant_id or "").strip().lower()) or {}
    sub = (t.get("subdomain") or "").strip().lower()
    if not sub:
        return ""
    if is_self_hosted():
        # T2358, many companies: EDABLO_PUBLIC_URL is the OPERATOR's panel; a company
        # is <subdomain>.<EDABLO_DOMAIN> with the same scheme and port (so a trial on
        # http://localhost:8080 links to http://acme.localhost:8080).
        from .tenant_manager import is_management_tenant
        if public and is_management_tenant(tenant_id):
            return public
        u = urlparse(public) if public else None
        scheme = (u.scheme if u and u.scheme else "https")
        port = f":{u.port}" if u and u.port else ""
        return f"{scheme}://{sub}.{_ROOT_DOMAIN}{port}"
    return f"https://{sub}.{_ROOT_DOMAIN}"


def invite_url(tenant_id: str, token: str) -> str:
    """Public set-password URL for a one-time token (React basename is /panel)."""
    base = panel_base_url(tenant_id)
    if not base or not token:
        return ""
    return f"{base}/panel/invite/{token}"


# ── templates ────────────────────────────────────────────────────────────────
def _one_line(value) -> str:
    """A name that goes into a subject: no line breaks, bounded (T2399)."""
    return " ".join(str(value or "").split())[:120]


_ONE_TIME = TEXTS[DEFAULT_LANG]["one_time"]


def _wrap(title: str, lead: str, url: str, cta: str, foot: str = _ONE_TIME,
          hint: str = TEXTS[DEFAULT_LANG]["fallback_link"]) -> str:
    """Minimal, client-safe HTML (tables/inline styles only, no external assets).

    T2399: every value is escaped here, once -- a workspace name such as
    `<a href=...>` is the customer's text and must reach the mail as text."""
    from html import escape
    title, lead, cta = escape(title or ""), escape(lead or ""), escape(cta or "")
    url = escape(url or "", quote=True)
    return (
        '<div style="font-family:Arial,Helvetica,sans-serif;font-size:14px;'
        'line-height:1.6;color:#374151;max-width:520px">'
        f'<p style="font-size:16px;font-weight:600;color:#111827;margin:0 0 12px">{title}</p>'
        f'<p style="margin:0 0 20px">{lead}</p>'
        f'<p style="margin:0 0 20px"><a href="{url}" '
        'style="background:#f47c20;color:#ffffff;text-decoration:none;'
        'padding:11px 20px;border-radius:10px;display:inline-block;font-weight:600">'
        f'{cta}</a></p>'
        f'<p style="margin:0 0 8px;color:#6b7280">{escape(hint)}</p>'
        f'<p style="margin:0 0 20px;word-break:break-all"><a href="{url}" '
        f'style="color:#f47c20">{url}</a></p>'
        f'<p style="margin:0;color:#6b7280;font-size:12px">{escape(foot)}</p>'
        '</div>'
    )


def _words(lang, ws: str):
    """-> (the language code, say(key, **more)). A key with a "_ws" twin takes it
    when the company has a name."""
    code = mail_lang(lang)
    table = TEXTS[code]

    def say(key, **more):
        full = key + "_ws" if ws and key + "_ws" in table else key
        return table[full].format(ws=ws, **more)

    return code, say


def _mail_html(code: str, say, title: str, lead: str, url: str, cta: str) -> str:
    return ('<div lang="%s">' % code
            + _wrap(title, lead, url, cta, foot=say("one_time"), hint=say("fallback_link"))
            + "</div>")


def invite_message(url: str, workspace_name: str = "", first_owner: bool = False,
                   lang: str = DEFAULT_LANG) -> dict:
    """{subject, html, text} of the invitation in `lang`."""
    ws = _one_line(workspace_name)
    code, say = _words(lang, ws)
    what = say("what_owner" if first_owner else "what_member")
    lead = f"{say('created')} {what} {say('activate')}"
    text = (f"{say('created')}\n\n{what}\n\n{say('invite_link_line', url=url)}\n\n"
            f"{say('valid')}")
    return {"subject": say("invite_subject"), "text": text,
            "html": _mail_html(code, say, say("invite_title"), lead, url, say("invite_button"))}


def reset_message(url: str, workspace_name: str = "", lang: str = DEFAULT_LANG) -> dict:
    """{subject, html, text} of the password-reset mail in `lang`."""
    ws = _one_line(workspace_name)
    code, say = _words(lang, ws)
    text = (f"{say('reset_lead_text')}\n\n{say('reset_link_line', url=url)}\n\n"
            f"{say('reset_foot_text')}")
    return {"subject": say("reset_subject"), "text": text,
            "html": _mail_html(code, say, say("reset_title"), say("reset_lead"), url,
                               say("reset_button"))}


_BODY_END = re.compile(r"(?i)</body\s*>|</html\s*>")


def with_company_footer(body: str, is_html: bool, workspace_name: str, lang: str | None = None) -> str:
    """T2740: the body of an automation's mail with the company's name under it. Every company
    sends from one address, so without it the reader cannot tell who wrote. The name is the
    customer's own text: one line, and escaped in HTML. No name -> the body as it is. No language -> the name alone,
    without words in a language the reader may not know."""
    from html import escape
    ws = _one_line(workspace_name)
    if not ws:
        return body
    line, attr = ws, ""
    if lang:
        code, say = _words(lang, ws)
        line, attr = say("automation_footer"), f' lang="{code}"'
    if not is_html:
        return f"{body.rstrip()}\n\n--\n{line}"
    foot = (f'<p{attr} style="margin:24px 0 0;color:#6b7280;font-size:12px;'
            f'font-family:Arial,Helvetica,sans-serif">{escape(line)}</p>')
    # A whole page as the body: inside it, since some mail programs drop what follows </body>.
    ends = [(m.group().lower().startswith("</body"), m.start()) for m in _BODY_END.finditer(body)]
    at = max(ends)[1] if ends else len(body)          # the last </body>, else the last </html>
    return body[:at] + foot + body[at:]


def code_wait_message(workspace_name: str = "", lang: str = DEFAULT_LANG) -> dict:
    """{subject, html, text}: the code step of this person's sign-in now waits."""
    from html import escape
    ws = _one_line(workspace_name)
    code, say = _words(lang, ws)
    parts = (say("wait_lead"), say("wait_what"))
    html = "".join(f"<p>{escape(p)}</p>" for p in parts)
    return {"subject": say("wait_subject"), "text": "\n\n".join(parts),
            "html": f'<div lang="{code}">{html}</div>'}


def send_code_wait_email(email: str, workspace_name: str = "", lang: str = DEFAULT_LANG) -> bool:
    return send_email(email, **code_wait_message(workspace_name, lang))


def send_invite_email(tenant_id: str, email: str, token: str,
                      workspace_name: str = "", first_owner: bool = False,
                      lang: str = DEFAULT_LANG) -> bool:
    """New account: "set your password" link. Returns True when the webhook accepted.

    T1752 S6: the mail used to say only that an account exists and that a password
    is needed. Someone who has never heard of EDABLO cannot tell from that whether
    this is a tool their employer bought, a newsletter or a phishing attempt -- and
    the safest reading of an unexplained "set your password" mail is to ignore it.
    One sentence says what the account IS and what the next screen will be.
    `first_owner` exists because those two answers genuinely differ: the person who
    receives a tenant lands on the setup screen with nothing built yet, and telling
    them they will "see the pages prepared for you" would be a promise nobody has
    kept yet.

    T2559: `lang` is the panel language of the person who invites.
    """
    url = invite_url(tenant_id, token)
    if not url:
        return False
    return send_email(email, **invite_message(url, workspace_name, first_owner, lang))


def send_reset_email(tenant_id: str, email: str, token: str,
                     workspace_name: str = "", lang: str = DEFAULT_LANG) -> bool:
    """Password reset (owner-forced or self-service "Forgot password"). T2559: `lang`
    is the language of the page that asked for it."""
    url = invite_url(tenant_id, token)
    if not url:
        return False
    return send_email(email, **reset_message(url, workspace_name, lang))
