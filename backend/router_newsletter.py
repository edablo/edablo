# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2641 -- /newsletter/*: what the sign-up field of edablo.com and the links in our mails talk to.

  GET  /newsletter/challenge            what the page needs to send once (public_form_guard)
  POST /newsletter/sign-up              always the same answer, given before the address is looked up
  GET  /newsletter/confirm/{token}      a page with a button; opening it changes nothing
  POST /newsletter/confirm/{token}      the button
  GET  /newsletter/unsubscribe/{token}  a page with a button
  POST /newsletter/unsubscribe/{token}  the button, and the one click of a mail program (RFC 8058)

No sign-in: the signed link is the right to do it. Only at the website's own address, and 404
until the newsletter is set up. The pages are plain HTML without a script.
"""
from html import escape

from fastapi import APIRouter, BackgroundTasks, Body, HTTPException, Request
from fastapi.responses import HTMLResponse

from . import newsletter as nl, public_form_guard as guard, public_form_uses as uses
from .limits import RateLimiter, ip_key
from .observability.swallow import swallow
from .tenant_context import request_host
from .tenant_manager import management_tenant_id

router = APIRouter(prefix="/newsletter", include_in_schema=False)

PER_DAY = 200          # sign-ups in total, and so the most confirmation mails in one day
_ASK = RateLimiter("newsletter sign-up", 30, 60)     # a sign-up takes two to four of them; an office is one visitor
_OPEN = RateLimiter("newsletter link", 30, 60)
# T2718: one address takes only a share of the day; far above what an office signs up
_SHARE = RateLimiter("newsletter sign-ups of one address", 20, 86400)
NOT_AN_ADDRESS = {"code": "newsletter_address", "params": {}}


def _cfg(request, limiter):
    cfg = nl.settings()
    if not cfg or request_host(request) != nl.host(cfg):
        raise HTTPException(status_code=404, detail="Not found")
    limiter.require(ip_key(request))
    return cfg


def _form():
    """The sign-up as public_form_guard and public_form_uses know a form link. Real ones start at 1."""
    return {"id": -1, "tenant_id": management_tenant_id(), "created_by": "", "label": "Newsletter sign-up",
            "max_per_day": PER_DAY, "full_hint": "Nothing to do, unless this happens every day."}


@router.get("/challenge")
def challenge(request: Request):
    _cfg(request, _ASK)
    return guard.issue(_form())


@router.post("/sign-up")
def sign_up(request: Request, tasks: BackgroundTasks, body: dict = Body(...)):
    cfg, form = _cfg(request, _ASK), _form()
    address = nl.clean(body.get("email"))
    if not address:
        raise HTTPException(status_code=422, detail=NOT_AN_ADDRESS)
    guard.spend(form, body)
    _SHARE.require(ip_key(request))
    with uses.one_today(form):
        tasks.add_task(nl.ask, cfg, address)
    return {"ok": True}


# ── the pages behind the links ───────────────────────────────────
_HEADERS = {
    "Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex, nofollow",
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; "
                               "base-uri 'none'; frame-ancestors 'none'"}
_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>{title} - edablo</title>
<style>
  body {{ margin: 0; background: #f8fafc; color: #1e293b; font: 17px/1.6 system-ui, -apple-system, "Segoe UI", sans-serif; }}
  main {{ max-width: 460px; margin: 12vh auto 0; padding: 0 20px; }}
  h1 {{ font-size: 1.6rem; line-height: 1.25; margin: 0 0 12px; }}
  p {{ margin: 0 0 20px; overflow-wrap: anywhere; }}
  button {{ font: inherit; font-weight: 600; color: #1e1e1e; background: #f47c20; border: 0; border-radius: 10px;
           min-height: 48px; padding: 10px 24px; cursor: pointer; }}
  button:focus-visible, a:focus-visible {{ outline: 3px solid #1e293b; outline-offset: 2px; }}
  a {{ color: #9c470a; }}
</style>
</head>
<body>
<main>
<h1>{title}</h1>
<p>{text}</p>
{button}<p><a href="{home}">edablo.com</a></p>
</main>
</body>
</html>
"""


def _page(cfg, title, text, button="", status=200):
    form = f'<form method="post"><p><button type="submit">{escape(button)}</button></p></form>\n' if button else ""
    return HTMLResponse(_PAGE.format(title=escape(title), text=escape(text), button=form, home=escape(cfg["url"], quote=True) + "/"),
                        status_code=status, headers=_HEADERS)


def _dead(cfg):
    """One page for used, too old and never ours."""
    return _page(cfg, "This link doesn't work any more",
                 "It was used already, or it is older than 7 days. If you have pressed the button before, you are on "
                 "the list and there is nothing to do. If not, please sign up again.", status=410)


def _gone(cfg):
    return _page(cfg, "You are not on the list", "This address is not on our newsletter list. We won't write to it.")


def _later(cfg):
    swallow("router_newsletter")
    return _page(cfg, "Please try again later", "Something doesn't work on our side right now. The link stays valid.", status=503)


@router.get("/confirm/{token}")
def confirm_page(token: str, request: Request):
    cfg = _cfg(request, _OPEN)
    try:
        row = nl.opened(cfg, "confirm", token)
    except Exception:
        return _later(cfg)
    if not row:
        return _dead(cfg)
    return _page(cfg, "Confirm your sign-up", f"Press the button, and {row['email']} gets our newsletter: only big news, "
                 "a few times a year. You can unsubscribe any time.", "Yes, send me the newsletter")


@router.post("/confirm/{token}")
def confirm(token: str, request: Request):
    cfg = _cfg(request, _OPEN)
    try:
        row = nl.opened(cfg, "confirm", token)
        if row:
            nl.confirm(cfg, row)
    except Exception:
        return _later(cfg)
    return _page(cfg, "You are on the list", "Thank you. We'll write when there is big news about edablo.") if row else _dead(cfg)


@router.get("/unsubscribe/{token}")
def unsubscribe_page(token: str, request: Request):
    cfg = _cfg(request, _OPEN)
    try:
        row = nl.opened(cfg, "unsubscribe", token)
    except Exception:
        return _later(cfg)
    if not row:
        return _gone(cfg)
    return _page(cfg, "Unsubscribe", f"Press the button, and we delete {row['email']} from our newsletter list.", "Unsubscribe")


@router.post("/unsubscribe/{token}")
def unsubscribe(token: str, request: Request):
    cfg = _cfg(request, _OPEN)
    try:
        row = nl.opened(cfg, "unsubscribe", token)
        if row:
            nl.remove(cfg, row)
    except Exception:
        return _later(cfg)
    return _page(cfg, "You are unsubscribed", "Your address is deleted from our newsletter list.") if row else _gone(cfg)
