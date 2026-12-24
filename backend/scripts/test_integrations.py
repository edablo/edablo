#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2357: Workspace > Integrations (backend/integrations.py, router_integrations.py) and what
the panel does when a service is not configured.

Nothing leaves the machine: every outgoing call is replaced.
Run: python3 backend/scripts/test_integrations.py"""
import importlib
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

NAMES = ("EDABLO_MODE", "GOOGLE_MAP_TILES_API_KEY", "GEO_PROVIDER", "GEO_API_KEY", "GEO_LANGUAGE", "NOMINATIM_URL",
         "PHOTON_URL", "OSRM_URL", "ANTHROPIC_API_KEY", "EDABLO_MAIL_WEBHOOK_URL", "AUTOMATION_ALERT_WEBHOOK_URL",
         "EDABLO_PUBLIC_URL", "EDABLO_LANGUAGE", "N8N_WEBHOOK_HOSTS", "N8N_WEBHOOK_SECRET", "TELEGRAM_BOT_TOKEN",
         "TELEGRAM_REPORT_CHAT_ID", "SECURITY_ALERT_CHAT_ID", "COMPOSE_PROFILES", "GLITCHTIP_BACKEND_DSN")
for n in NAMES:
    os.environ.pop(n, None)
os.environ["EDABLO_BOOTSTRAP"] = "off"

from fastapi import FastAPI, Depends, HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
import requests  # noqa: E402

from backend import edablo_mode, geo_common, integrations, mailer, router_geo  # noqa: E402
from backend import router_actions, router_integrations, security_alerts, webhook_url_guard  # noqa: E402
from backend.deps import get_current_user  # noqa: E402

failed = 0


def check(what, ok, detail=""):
    global failed
    print("%s  %s%s" % ("PASS" if ok else "FAIL", what, "" if ok else "\n      " + str(detail)))
    failed += 0 if ok else 1


class env:
    """Set variables for one block; None removes."""
    def __init__(self, **kw):
        self.kw = kw

    def __enter__(self):
        self.old = {k: os.environ.get(k) for k in self.kw}
        self._put(self.kw)

    def __exit__(self, *_):
        self._put(self.old)

    @staticmethod
    def _put(kw):
        for k, v in kw.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def states(e):
    return {i["id"]: i["state"] for i in integrations.status(e)}


def item(e, id_):
    return next(i for i in integrations.status(e) if i["id"] == id_)


# -- 1. states ----------------------------------------------------------------
check("an empty .env: off, or a free public server",
      states({}) == {"satellite": "off", "geocoding": "builtin", "routing": "builtin", "ai": "off", "mail": "off",
                     "n8n": "off", "telegram": "off", "pdf": "off", "office": "off", "cad": "off", "errors": "off"}, states({}))
FULL = {"GOOGLE_MAP_TILES_API_KEY": "SECRET-g", "GEO_PROVIDER": "geoapify", "GEO_API_KEY": "SECRET-geo",
        "OSRM_URL": "http://osrm:5000/SECRET-path", "ANTHROPIC_API_KEY": "SECRET-a",
        "EDABLO_MAIL_WEBHOOK_URL": "https://user:SECRET-pw@n8n.example.com/webhook/SECRET-hook",
        "EDABLO_PUBLIC_URL": "https://panel.example.com/", "N8N_WEBHOOK_HOSTS": "n8n.example.com",
        "N8N_WEBHOOK_SECRET": "SECRET-n", "TELEGRAM_BOT_TOKEN": "SECRET-t", "TELEGRAM_REPORT_CHAT_ID": "SECRET-c",
        "COMPOSE_PROFILES": "pdf,https, office,cad", "OFFICE_CONVERT_URL": "http://office-gate:3000", "GLITCHTIP_BACKEND_DSN": "https://SECRET-d@errors.example.com/1"}
check("a full .env: everything on", set(states(FULL).values()) == {"on"}, states(FULL))
check("a full .env: nothing missing", not any(i["missing"] for i in integrations.status(FULL)))
out = json.dumps([integrations.status(FULL), integrations.addresses(FULL)])
check("no value of a setting is in the answer", "SECRET" not in out, out)
check("...and the planted marker would be seen", "SECRET" in json.dumps(FULL))
check("a provider without its key says so, and names the server really used",
      (lambda i: i["state"] == "partial" and i["missing"] == ["GEO_API_KEY"] and "nominatim" in i["using"])(
          item({"GEO_PROVIDER": "locationiq"}, "geocoding")))
check("an unknown provider name is not shown as working", item({"GEO_PROVIDER": "gogle"}, "geocoding")["state"] == "partial")
check("an own Nominatim is 'on' and named", item({"NOMINATIM_URL": "http://nominatim:8080"}, "geocoding")["using"] == "nominatim:8080")
check("mail without the public address is incomplete",
      item({"EDABLO_MAIL_WEBHOOK_URL": "https://n8n.example.com/x"}, "mail")["missing"] == ["EDABLO_PUBLIC_URL"])
check("half of Telegram is incomplete", item({"TELEGRAM_BOT_TOKEN": "x"}, "telegram")["missing"] == ["TELEGRAM_REPORT_CHAT_ID"])
check("no public address: no address to copy", integrations.addresses({})["records"] == "")
check("the manual is linked in the repository the image is named after",
      integrations.docs_url("ghcr.io/acme/panel") .startswith("https://github.com/acme/panel/blob/main/docs/manual/"))

# -- 2. the routes: single only, owner only ------------------------------------
# The shape deps.get_current_user returns: the address is the session's login, the user has none.
who = {"role": "owner", "user": {"name": "Owner", "role": "owner"}, "tenant_id": "main", "session": {"login": "owner@example.com"}}
app = FastAPI()
app.include_router(router_integrations.router, dependencies=[Depends(edablo_mode.require_single)])
app.dependency_overrides[get_current_user] = lambda: who
import backend.admin_audit as _aa   # noqa: E402
_aa.log_change = lambda *a, **k: None   # T2448: a test sends an audit row; there is no database here to wait for
client = TestClient(app, raise_server_exceptions=False)
check("our servers: the list is 404", client.get("/api/integrations").status_code == 404)
check("our servers: a test is 404", client.post("/api/integrations/ai/test").status_code == 404)
main_src = open(os.path.join(ROOT, "backend", "main.py"), encoding="utf-8").read()
check("main.py mounts the router behind that same gate",
      "app.include_router(integrations_router, dependencies=_SINGLE_ONLY)" in main_src
      and "_SINGLE_ONLY = [_Depends(_require_single)]" in main_src)

with env(EDABLO_MODE="single", **FULL):
    r = client.get("/api/integrations")
    check("self-hosted: the owner gets the list", r.status_code == 200 and len(r.json()["items"]) == 11, r.text)
    check("...without a single value", "SECRET" not in r.text, r.text)
    owner, who = who, {"role": "manager", "user": {"email": "m@example.com", "role": "manager"}, "tenant_id": "main", "session": {}}
    check("self-hosted: anybody else is refused (list)", client.get("/api/integrations").status_code == 403)
    check("self-hosted: anybody else is refused (test)", client.post("/api/integrations/ai/test").status_code == 403)
    who = owner
    check("an unknown name is 404", client.post("/api/integrations/nope/test").status_code == 404)

    # -- 3. a failing service: a sentence, never the exception's text ------------
    real_get, real_post = requests.get, requests.post

    def boom(url, *a, **kw):
        raise requests.ConnectionError("cannot reach %s with SECRET-in-text" % url)
    requests.get = requests.post = boom
    requests.Session.request = lambda self, m, url, **kw: boom(url)
    try:
        for name in ("satellite", "geocoding", "routing", "mail", "n8n", "telegram", "pdf", "office", "cad"):
            r = client.post("/api/integrations/%s/test" % name)
            check("%s unreachable: ok=false and no leak" % name,
                  r.status_code == 200 and r.json()["ok"] is False and "SECRET" not in r.text and len(r.json()["message"]) > 20, r.text)
        check("the same test again at once is 429", client.post("/api/integrations/pdf/test").status_code == 429)

        class Answer:
            ok, status_code, text = True, 200, "ok"

            @staticmethod
            def json():
                return {"code": "Ok"}
        sent = {}

        def good(url, *a, **kw):
            sent[url] = kw
            return Answer
        requests.get = requests.post = good
        router_integrations._next.clear()
        for name in ("routing", "mail", "n8n", "telegram", "pdf", "office"):
            r = client.post("/api/integrations/%s/test" % name)
            check("%s answering: ok=true" % name, r.json().get("ok") is True, r.text)
        mail = next(v for k, v in sent.items() if "webhook" in k)
        check("the test mail goes to the person who pressed the button, with the secret header",
              mail["json"]["recipient"] == "owner@example.com" and mail["headers"].get(integrations.SECRET_HEADER) == "SECRET-n", mail)
    finally:
        requests.get, requests.post = real_get, real_post

with env(EDABLO_MODE="single"):
    router_integrations._next.clear()
    r = client.post("/api/integrations/satellite/test")
    check("testing what is not configured names the variable", r.json() == {
        "ok": False, "message": "Not configured yet: set ESRI_MAP_API_KEY in .env first."}, r.text)

# -- 4. behaviour that differs self-hosted, and does not on our servers ---------
from backend import outbound_http   # noqa: E402
with env(N8N_WEBHOOK_SECRET="m", N8N_WEBHOOK_HOSTS="n8n.example.com", N8N_WEBHOOK_TENANTS="t1"):
    check("secret header: the one the code sends",
          outbound_http.secret_headers("https://n8n.example.com/x", tenant="t1")
          == dict.fromkeys(integrations.SECRET_HEADERS, "m") and integrations.SECRET_HEADER in integrations.SECRET_HEADERS)
with env(N8N_WEBHOOK_HOSTS="n8n.example.com"):
    check("ours: a table webhook may not call a button host", "n8n.example.com" in webhook_url_guard.deny_domains())
    check("ours: a refused button host is explained as before", router_actions._hosts_hint() == "")
    check("ours: alerts stay Polish", security_alerts._t("pl", "en") == "pl")
    with env(EDABLO_MODE="single"):
        check("self-hosted: it may", "n8n.example.com" not in webhook_url_guard.deny_domains())
        check("self-hosted: the refusal says where to allow it", "N8N_WEBHOOK_HOSTS" in router_actions._hosts_hint())
        check("self-hosted: alerts are English", security_alerts._t("pl", "en") == "en")
        check("self-hosted: the time carries its zone", security_alerts._now_str(60) == "1970-01-01 00:01 UTC")

sent_to = []
real_post = requests.post
requests.post = lambda url, **kw: (sent_to.append(url), type("R", (), {"status_code": 200, "text": "ok"}))[1]
try:
    with env(EDABLO_MAIL_WEBHOOK_URL="https://mail.example.com/hook", N8N_WEBHOOK_HOSTS="other.example.com"):
        check("ours: a mail webhook outside the list is refused", mailer.deliver("a@example.com", "s")[0] != mailer.DELIVERED and not sent_to)
        with env(EDABLO_MODE="single"):
            check("self-hosted: the mail webhook needs no second entry", mailer.deliver("a@example.com", "s")[0] == mailer.DELIVERED)
            outcome = mailer.deliver_payload({"recipient": "a@example.com"}, url="https://evil.example.com/x")[0]
            check("...but any other host still does", outcome != mailer.DELIVERED and len(sent_to) == 1, sent_to)
finally:
    requests.post = real_post

check("ours: address language unchanged", geo_common._language() == "pl,en")
check("ours: public servers unchanged", router_geo._NOMINATIM_URL == "https://nominatim.openstreetmap.org"
      and router_geo._PHOTON_URL == "https://photon.komoot.io" and geo_common.MIN_GAP["nominatim"] == 1.05 and geo_common.LANG[:2] == "pl")
with env(EDABLO_MODE="single", EDABLO_LANGUAGE="de"):
    check("self-hosted: the installation's language", geo_common._language() == "de,en")
with env(EDABLO_MODE="single"):
    check("self-hosted: English by default", geo_common._language() == "en")
with env(GEO_LANGUAGE="es", NOMINATIM_URL="http://nominatim:8080/", PHOTON_URL="off"):
    importlib.reload(geo_common)
    importlib.reload(router_geo)
    urls = []
    router_geo._get = lambda provider, url, *a, **kw: urls.append(url) or []
    router_geo._nominatim_search("x", 1, "")
    check("an own address server is the one asked", urls == ["http://nominatim:8080/search"], urls)
    check("...and is not held to one request a second", geo_common.MIN_GAP["nominatim"] < 0.2)
    check("PHOTON_URL=off asks nobody", router_geo._photon_search("x", 1) == [] and len(urls) == 1, urls)

try:
    edablo_mode.require_single()
    check("require_single refuses on our servers", False)
except HTTPException as e:
    check("require_single refuses on our servers", e.status_code == 404)

print("\n%s" % ("%d FAILED" % failed if failed else "all passed"))
sys.exit(1 if failed else 0)
