# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_integrations.py -- T2357 (epic T719): Workspace > Integrations.
#
#   GET  /api/integrations             state of every outside service, addresses to copy
#   POST /api/integrations/{id}/test   one real call to it; {"ok": bool, "message": str}
#
# Owner only, and only self-hosted (main.py mounts it behind require_single): on our own
# servers these settings belong to the platform, not to a tenant. In an installation for
# many companies (T2358) they belong to the operator: installation.require_admin.
#
# A test's answer is a sentence written here. The text of an exception or of a service's
# reply is never passed on: `requests` puts the whole URL into its exceptions, and the
# Telegram token, the Google key and the webhook path are all part of a URL.
import threading
import time

import requests
from fastapi import APIRouter, Depends, HTTPException
from .admin_audit import admin_act, audited_routes   # T2448 p4

from . import installation, integrations, update_check
from .deps import get_current_user

router = APIRouter(prefix="/api/integrations", tags=["integrations"], route_class=audited_routes(
    integrations_test=admin_act("integration.test"),   # a test sends a real message / call, so it is an act
))

TIMEOUT = 8
# A test is a real call (a mail, a Telegram message, a paid API): one per service at a time
# and not more often than this, whoever presses the button.
EVERY = 5.0
_lock = threading.Lock()
_next = {}


@router.get("")
def integrations_status(current=Depends(get_current_user)):
    installation.require_admin(current)
    return {"items": integrations.status(), "addresses": integrations.addresses(),
            "docs": integrations.docs_url(update_check.default_image())}


def _unreachable(what, exc):
    print("[integrations] %s: %s" % (what, type(exc).__name__), flush=True)   # the class only, see the header
    return False, "%s did not answer. Check the address, and that this server can reach it." % what


def _test_satellite(current):
    from . import router_map_tiles as tiles
    esri = tiles.provider()[0] == "esri"
    try:
        tiles.check_provider()
    except tiles.ImageryUnavailable:
        if esri:
            return False, ("Esri refused the key. Check that it has not expired, that it has the privilege "
                           "Basemap styles service, and that the free allowance is not used up.")
        return False, ("Google refused the key. Google gives no satellite pictures to new accounts in the European "
                       "Economic Area; use Esri there. Otherwise check that the Map Tiles API is enabled, billing "
                       "is on, and the key's restrictions allow this server's IP address.")
    except requests.RequestException as exc:
        return _unreachable("Esri" if esri else "Google Map Tiles", exc)
    text = "%s accepted the key. Satellite is now offered on every map." % ("Esri" if esri else "Google")
    if tiles.labels_refused():
        text += (" The map \"Satellite + labels\" shows no names yet: add the privilege Static basemap tiles "
                 "to the key at Esri, then generate the key again, because the change ends the old one.")
    return True, text


def _test_geocoding(current):
    from . import router_geo as geo
    name, key = geo._provider_for(current)
    try:
        rows = geo._PROVIDERS[name]["search"]("Berlin", 1, key)
    except requests.HTTPError as exc:
        code = getattr(exc.response, "status_code", 0)
        return False, "The address service refused the request (HTTP %s)%s." % (
            code, "; check GEO_API_KEY" if code in (401, 403) else "")
    except requests.RequestException as exc:
        return _unreachable("The address service", exc)
    if not rows:
        return False, "The address service answered, but found nothing for a test address."
    return True, "The address service works."


def _test_routing(current):
    from . import router_geo as geo
    from .geo_common import UA
    # Two points about 1 km apart in Monaco: the smallest map extract people use for a try-out
    # covers one country, so a server without this area still answers -- with "NoSegment".
    url = "%s/route/v1/driving/7.4190,43.7310;7.4270,43.7390" % geo._OSRM_URL
    try:
        r = requests.get(url, params={"overview": "false"}, headers={"User-Agent": UA}, timeout=TIMEOUT)
        code = (r.json() or {}).get("code")
    except (requests.RequestException, ValueError) as exc:
        return _unreachable("The route server", exc)
    if code in ("Ok", "NoSegment", "NoRoute"):
        return True, "The route server works."
    return False, "The route server answered with an error (HTTP %s)." % r.status_code


def _test_ai(current):
    from . import anthropic_client
    return anthropic_client.check_key()


def _test_mail(current):
    from . import mailer
    # The address a person signs in with: the session's login (the user dict has no e-mail).
    to = ((current.get("session") or {}).get("login") or "").strip()
    outcome, reason = mailer.deliver(
        to, "edablo: test message", text="E-mail from this edablo installation works.",
        html="<p>E-mail from this edablo installation works.</p>")
    smtp = mailer.smtp_settings()
    if outcome == mailer.DELIVERED:
        who = "The mail server" if smtp else "Your webhook"
        return True, "%s accepted the message for %s. Check that it arrived." % (who, to)
    if outcome == mailer.PERMANENT:
        return False, "The message to %s was rejected for good. Check the address." % to
    if smtp:
        # mail_smtp writes its own reasons: no server reply and no exception text in them.
        return False, "The test message was not sent: %s." % reason
    return False, "The webhook did not accept the message. Check the address, the secret header and the workflow's log."


def _test_n8n(current):
    bad = []
    for host in integrations.webhook_hosts():
        try:
            # /healthz is n8n's own; any answer at all proves the host is there.
            requests.get("https://%s/healthz" % host, timeout=TIMEOUT, allow_redirects=False)
        except requests.RequestException as exc:
            print("[integrations] n8n host %s: %s" % (host, type(exc).__name__), flush=True)
            bad.append(host)
    if bad:
        return False, "No answer over https from: %s." % ", ".join(bad)
    return True, "Every listed host answers over https. Run a button in test mode to check a workflow."


def _test_telegram(current):
    from . import security_alerts
    if security_alerts._telegram("edablo: test message. Security alerts will arrive in this chat."):
        return True, "Sent. The test message is in your chat."
    return False, "Telegram refused the message. Check the token, the chat id, and that the bot is in that chat."


def _test_pdf(current):
    from . import pdf_gotenberg
    if pdf_gotenberg.is_available():
        return True, "The PDF service works."
    return False, "The PDF service does not answer. Is the gotenberg container running? (sudo docker compose ps)"


def _test_office(current):
    from . import office_convert
    if office_convert.is_available():
        return True, "The Office preview service works."
    return False, "The Office preview service does not answer. Are the containers office and office-gate running? (sudo docker compose ps)"


def _test_cad(current):
    from . import cad_derivative
    if cad_derivative.worker_alive():
        return True, "The converter of large 3D models works."
    return False, "The converter of large 3D models does not answer. Is the cad container running? (sudo docker compose ps)"


TESTS = {"satellite": _test_satellite, "geocoding": _test_geocoding, "routing": _test_routing,
         "ai": _test_ai, "mail": _test_mail, "n8n": _test_n8n, "telegram": _test_telegram,
         "pdf": _test_pdf, "office": _test_office, "cad": _test_cad}


@router.post("/{integration}/test")
def integrations_test(integration: str, current=Depends(get_current_user)):
    installation.require_admin(current)
    item = next((i for i in integrations.status() if i["id"] == integration), None)
    if item is None or integration not in TESTS:
        raise HTTPException(status_code=404, detail="Unknown integration")
    if not item["testable"]:
        return {"ok": False, "message": "Not configured yet: set %s in .env first." % " and ".join(item["missing"])}
    with _lock:
        if time.monotonic() < _next.get(integration, 0.0):
            raise HTTPException(status_code=429, detail="Wait a few seconds before the next test")
        _next[integration] = time.monotonic() + EVERY
    ok, message = TESTS[integration](current)
    return {"ok": ok, "message": message}
