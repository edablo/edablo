# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_automation_email.py
# T1746 (the maintainer, 2026-09-19): "użyjmy naszego klienta poczty EDABLO" -- mail sent
# from an automation goes through backend/mailer.py (the n8n "EDABLO send email"
# webhook that fronts SMTP), NOT through Baserow's own smtp_email action.
#
# WHY THE ACTION CANNOT JUST BE BASEROW'S. `smtp_email` is offered in the step
# catalogue and there is no EMAIL_SMTP* variable anywhere in the compose mirror
# or the backend, so the step fails at runtime -- an action that looks configured
# and is not. Meanwhile the panel already HAS a working mail path, used by every
# invite and reset. This route is that path, reachable from an automation.
#
# HOW AN AUTOMATION REACHES IT. The step is materialised as an ordinary
# http_request node: POST here, with the tenant's key in X-Automation-Key. The
# node has to carry a credential, and a node config is readable by anyone who can
# open the automation -- so the credential it carries is minted with scope
# 'email'. Presented to the link-mint route it is simply invalid. That is the
# whole reason the scope column exists (T1743 removed the readable copy of keys
# at rest; this puts a readable copy back into a node config by necessity, so
# what it can DO is what had to shrink).
#
# WHAT THIS ROUTE OWES ITS CALLER, given the caller is a machine with no UI:
# an answer it can act on. A bad address is 422 and names the address (it is in
# the automation's own config -- the author must be able to fix it); a relay
# hiccup is 503 so Baserow's run history shows a retryable failure; over the
# hourly cap is 429. Every send is audited.


import html
import os
import re
import threading

from fastapi import APIRouter, Body, HTTPException, Request

from . import mailer
from .audit import log_change
from .limits import RateLimiter, ip_key   # T2443
from .edablo_mode import is_single
from .mail_texts import DEFAULT_LANG, LANGS
from .pdf_sanitize import sanitize_rich_html
from .router_automation_keys import _verify_automation_key, key_is_known

router = APIRouter()


# ── T1746: "Send email (EDABLO)" ─────────────────────────────────────────────
# A PANEL-level action type. Baserow has no node that speaks to our mail client,
# so the panel materialises one out of the node Baserow does have: an
# http_request pointed at /api/automations/email, carrying a key minted for this
# node alone with scope 'email'.
#
# The request body is composed with to_json() on every user-supplied part. That
# is not decoration: `to` and `subject` normally come from a row, and one
# apostrophe or quotation mark in a customer name would otherwise produce
# malformed JSON and a run that fails for a reason nobody can read. to_json is in
# the runtime function registry (baserow_formula_reference), so this is a
# function that exists rather than one that looks plausible.
EDABLO_EMAIL_TYPE = "edablo_email"
_EMAIL_BODY_HEAD = "concat('{\"to\":', to_json("
_EMAIL_BODY_MID1 = "), ',\"subject\":', to_json("
_EMAIL_BODY_MID2 = "), ',\"body\":', to_json("
_EMAIL_BODY_TAIL = "), ',\"html\":', '"


def compose_email_body(to_f: str, subject_f: str, body_f: str, is_html: bool) -> str:
    """The three authored formulas -> one body_content formula. Kept next to the
    parser below so the pair cannot drift."""
    return (_EMAIL_BODY_HEAD + (to_f or "''")
            + _EMAIL_BODY_MID1 + (subject_f or "''")
            + _EMAIL_BODY_MID2 + (body_f or "''")
            + _EMAIL_BODY_TAIL + ("true" if is_html else "false") + "', '}')")


def parse_email_body(expr: str):
    """body_content -> {to, subject, body, html}, or None when this node was
    hand-edited into a shape we did not write. None is a real answer, not a
    failure: the client then falls back to the plain HTTP card, so a node that
    someone customised keeps working and stays editable instead of being
    silently rewritten by a form that cannot represent it."""
    e = expr or ""
    if not e.startswith(_EMAIL_BODY_HEAD) or _EMAIL_BODY_TAIL not in e:
        return None
    rest = e[len(_EMAIL_BODY_HEAD):]
    if _EMAIL_BODY_MID1 not in rest:
        return None
    to_f, rest = rest.split(_EMAIL_BODY_MID1, 1)
    if _EMAIL_BODY_MID2 not in rest:
        return None
    subject_f, rest = rest.split(_EMAIL_BODY_MID2, 1)
    if _EMAIL_BODY_TAIL not in rest:
        return None
    body_f, tail = rest.split(_EMAIL_BODY_TAIL, 1)
    # The tail must be EXACTLY what we emit. A prefix match ("starts with true")
    # accepted a truncated body and showed it in the mail card, which would then
    # silently rewrite a node that was not ours to rewrite -- found by the parity
    # guard, not by reading this function.
    if tail not in ("true', '}')", "false', '}')"):
        return None
    return {"to": to_f, "subject": subject_f, "body": body_f,
            "html": tail.startswith("true")}


_FORMULA_VERSION = "0.1"   # mirrors frontend/src/components/automations/formula.js


def _f(expr: str) -> dict:
    """A service field on the wire. Baserow wants the OBJECT shape
    ({formula, version, mode}), which is what the editor's writeFormula sends --
    a bare string here would be a different type on a field the editor then
    re-reads, so the two must agree."""
    return {"formula": expr, "version": _FORMULA_VERSION, "mode": "simple"}


MAX_RECIPIENTS = 20
MAX_SUBJECT = 300
MAX_BODY = 100_000
MAX_PARTS = 1000

# Per-tenant hourly cap. A runaway automation on a 10k-row table would otherwise
# empty the relay's reputation before anyone noticed; the tenant, not the key, is
# the unit because a tenant can mint more keys.
_CAP_PER_HOUR = 60
_CAP_WINDOW = 3600.0
_BAD_KEY = RateLimiter("wrong automation email keys", 20, 600.0)   # T2448
_cap_lock = threading.Lock()
_sent = RateLimiter("automation email", _CAP_PER_HOUR, _CAP_WINDOW)   # T2443: limits.py; key = tenant


def _over_cap(tenant_id: str, n: int = 1) -> int:
    """T2409: the cap counts MAILS, not calls: n recipients use n of the allowance. Remaining
    allowance, or -1 when this call would pass the cap (then nothing is used)."""
    with _cap_lock:
        if _sent.count(tenant_id) + n > _CAP_PER_HOUR:
            return -1
        for _ in range(n):
            left = _sent.take(tenant_id)
        return left


def _recipients(raw) -> list:
    """Split the `to` field into addresses. It arrives as ONE string because the
    automation builds it from a formula -- often straight out of a row field --
    so "a@example.org, b@example.org" and a single address are the same shape here."""
    if isinstance(raw, list):
        parts = [str(x) for x in raw]
    else:
        parts = str(raw or "").replace(";", ",").split(",")
    return [p.strip() for p in parts if p.strip()]


def _join_to(parts) -> str:
    """T2740: the To field as the card saves it when it takes values from the data (frontend
    mailParts.js): {"typed": the author's own text}, {"value": one value}. The author may type
    several addresses; one value gives at most one, so a record cannot add recipients. More
    than one refuses the whole mail: a list cut short would go unnoticed."""
    if not isinstance(parts, list) or len(parts) > MAX_PARTS:
        raise HTTPException(status_code=422, detail=f"The To field must be a list of at most {MAX_PARTS} parts.")
    out = []
    for p in parts:
        kind, value = next(iter(p.items())) if isinstance(p, dict) and len(p) == 1 else (None, None)
        if kind not in ("typed", "value"):
            raise HTTPException(status_code=422, detail="A part of the To field is not typed or value.")
        value = "" if value is None else str(value)
        if kind == "value":
            if len(_recipients(value)) > 1 or sum("@" in w for w in re.split(r"[,;\s]+", value)) > 1:
                raise HTTPException(status_code=422, detail=(
                    "The mail was not sent: a value from a record in To may hold only one address, and this one "
                    f"holds more: {' '.join(value.split())[:120]}"))
            value = value.strip(" \t\r\n,;")
        out.append(value)
    return "".join(out)


def _join_parts(parts) -> str:
    """T2677: a body in HTML mode as the card saves it (frontend mailParts.js): a list of
    {"html": the author's own markup}, {"text": a value, shown as it stands in the record},
    {"rich": a value the author inserts as HTML, cleaned with the allow-list}."""
    if not isinstance(parts, list) or len(parts) > MAX_PARTS:
        raise HTTPException(status_code=422, detail=f"The body must be a list of at most {MAX_PARTS} parts.")
    out, size = [], 0
    for p in parts:
        kind, value = next(iter(p.items())) if isinstance(p, dict) and len(p) == 1 else (None, None)
        if kind not in ("html", "text", "rich"):
            raise HTTPException(status_code=422, detail="A part of the body is not html, text or rich.")
        value = "" if value is None else str(value)
        size += len(value)
        if size > MAX_BODY:
            raise HTTPException(status_code=422, detail=f"Body is longer than {MAX_BODY} characters.")
        out.append(value if kind == "html" else html.escape(value) if kind == "text" else sanitize_rich_html(value))
    return "".join(out)


# Names reserved by RFC 2606 / 6761: no mailbox can exist there.
_NOBODY = (".example", ".test", ".invalid", "example.com", "example.org", "example.net")


def _simulated(tenant_id: str, addr: str) -> bool:
    """T2396: a demo tenant (id `demo-*`, the registry's own word) writes its story to
    made-up addresses. Handing those to the relay only earns bounces, so the step succeeds
    and is audited as simulated. Any other recipient, and any other tenant, is delivered."""
    domain = addr.rsplit("@", 1)[-1].strip().lower().rstrip(".")
    return str(tenant_id or "").startswith("demo-") and any(
        domain == n.lstrip(".") or domain.endswith("." + n.lstrip(".")) for n in _NOBODY)


def _step_lang(request):
    """T2740: the language of the line under the mail, or None = the company's name alone.
    First the language the step was saved in: the editor writes it as Accept-Language (the
    header a copy of the workspace already keeps). Then EDABLO_LANGUAGE, the only language kept
    on the server, and only where the installation IS the company. English there is also what
    stands when nobody chose, so it does not count as an answer."""
    own = str(request.headers.get("accept-language") or "").strip()[:2].lower()
    if own in LANGS:
        return own
    lang = (os.environ.get("EDABLO_LANGUAGE") or "").strip().lower()
    return lang if lang in LANGS and lang != DEFAULT_LANG and is_single() else None


def _company_name(tenant_id: str) -> str:
    from .tenant_manager import get_tenant
    return str((get_tenant(tenant_id) or {}).get("name") or "")


@router.post("/api/automations/email")
def automation_email(request: Request, body: dict = Body(...)):
    # T2409: no per-IP limit here. Every automation of every company calls from the one Baserow
    # address, so a shared per-IP counter stopped a 35-mail loop at mail 31 and let one company
    # block the others. The brake is the per-tenant cap below (counted per recipient).
    # T2448: wrong keys are counted per address like the mint route (20 / 10 min). Only a WRONG key
    # is answered 429 once over the count: a valid key from the same shared address still passes.
    # T2462: and it is answered BEFORE the key lookup, from the list in memory.
    _ip = ip_key(request)
    if _BAD_KEY.count(_ip) >= 20 and not key_is_known(request.headers.get("x-automation-key"), "email"):
        raise HTTPException(status_code=429, detail="Too many requests.")
    try:
        k = _verify_automation_key(request, scope="email")
    except HTTPException as exc:
        if exc.status_code == 401:
            _BAD_KEY.add(_ip)
        raise
    tenant_id = k["tenant_id"]

    to = _recipients(_join_to(body["to_parts"]) if body.get("to_parts") is not None else body.get("to"))
    subject = str(body.get("subject") or "").strip()
    in_parts = body.get("parts") is not None
    text = _join_parts(body["parts"]) if in_parts else str(body.get("body") or body.get("text") or "")
    is_html = in_parts or bool(body.get("html"))

    if not to:
        raise HTTPException(status_code=422, detail="No recipient - the To field resolved to nothing.")
    if len(to) > MAX_RECIPIENTS:
        raise HTTPException(status_code=422,
                            detail=f"Too many recipients ({len(to)}); the limit is {MAX_RECIPIENTS}.")
    bad = [a for a in to if not mailer.looks_like_email(a)]
    if bad:
        # Named, not generic: this address comes from the automation's own
        # config or from a row the author controls, and a run history that says
        # only "invalid recipient" leaves them guessing which one.
        raise HTTPException(status_code=422, detail=f"Not a valid email address: {bad[0]}")
    if not subject:
        raise HTTPException(status_code=422, detail="Subject is empty.")
    if len(subject) > MAX_SUBJECT:
        raise HTTPException(status_code=422, detail=f"Subject is longer than {MAX_SUBJECT} characters.")
    if not text.strip():
        raise HTTPException(status_code=422, detail="Body is empty.")
    if len(text) > MAX_BODY:
        raise HTTPException(status_code=422, detail=f"Body is longer than {MAX_BODY} characters.")

    from . import public_demo
    if public_demo.mail_blocked(tenant_id):   # T2386: anyone edits the rows an address comes from
        raise HTTPException(status_code=403, detail="The public demo does not send email.")

    left = _over_cap(tenant_id, len(to))
    if left < 0:
        raise HTTPException(status_code=429,
                            detail=f"This workspace may send {_CAP_PER_HOUR} automation emails per hour; this call of {len(to)} would pass it.")

    text = mailer.with_company_footer(text, is_html, _company_name(tenant_id), _step_lang(request))

    sent, failed, simulated = [], [], []
    for addr in to:
        if _simulated(tenant_id, addr):
            simulated.append(addr)
            continue
        outcome, reason = mailer.deliver(addr, subject,
                                         html=text if is_html else "",
                                         text="" if is_html else text)
        if outcome == mailer.DELIVERED:
            sent.append(addr)
        else:
            failed.append((addr, outcome, reason))

    try:
        log_change("automation_email", None, None,
                   {"to": to, "subject": subject[:120], "sent": len(sent),
                    "failed": [f[0] for f in failed], "key_id": k["id"],
                    **({"simulated": simulated} if simulated else {})},
                   current={"tenant_id": tenant_id,
                            "session": {"login": k.get("created_by") or "automation"}},
                   source="automation")
    except Exception as exc:                      # audit must not sink a sent mail
        print(f"[T1746] audit skipped: {exc}")

    if not failed:
        return {"ok": True, "sent": len(sent), "remaining": left,
                **({"simulated": len(simulated)} if simulated else {})}
    # A hard rejection is the author's to fix (422); anything else is retryable,
    # and 503 is what makes Baserow's run history show it as such.
    permanent = [f for f in failed if f[1] == mailer.PERMANENT]
    if permanent and len(permanent) == len(failed):
        raise HTTPException(status_code=422,
                            detail=f"Rejected for {permanent[0][0]}: {permanent[0][2] or 'address refused'}")
    raise HTTPException(status_code=503,
                        detail=f"Mail delivery failed for {failed[0][0]}: {failed[0][2] or 'try again'}")
