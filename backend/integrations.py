# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/integrations.py -- T2357 (epic T719, self-hosted EDABLO): which outside services
# this installation is connected to, for the screen Workspace > Integrations.
#
# The settings live in .env and only there (same decision as for the AI key, T2339): the
# screen neither stores nor shows them. So status() answers with states, NAMES of variables
# and host names -- never with the value of a key, a token or a whole URL (a webhook URL is
# itself a secret: whoever has it can call it). test_integrations.py plants a marker in
# every secret and looks for it in the answer.
#
# A leaf on purpose (standard library only): the screenshot script and the tests import it
# without the rest of the panel.
import os
from urllib.parse import urlparse

from . import mail_smtp
from .compose_profiles import enabled as profile_on

ON, OFF, PARTIAL, BUILTIN = "on", "off", "partial", "builtin"

KEYED_GEOCODERS = ("locationiq", "geoapify")
# n8n's side of the shared secret: the header every call from EDABLO carries, and the name
# the documentation and the Integrations screen show.
SECRET_HEADER = "X-EDABLO-Secret"
# T2568: every call carries the same value under each of these names. The second is the older
# one, which workflows set up earlier check; do not remove it.
SECRET_HEADERS = (SECRET_HEADER, "X-EDABLO-Secret")


def _v(env, name):
    return (env.get(name) or "").strip()


def _host(url):
    """Host (and port, when one is given) of a URL; "" when it is not one."""
    try:
        p = urlparse(url)
        return (p.hostname or "") + (":%d" % p.port if p.port else "")
    except ValueError:
        return ""


def webhook_hosts(env=None):
    return [h.strip().lower() for h in _v(os.environ if env is None else env, "N8N_WEBHOOK_HOSTS").split(",") if h.strip()]


def _item(id_, state, missing=(), using="", testable=False):
    return {"id": id_, "state": state, "missing": list(missing), "using": using,
            "testable": bool(testable)}


def status(env=None):
    """One row per integration. `missing` = the variables to set in .env; `using` = the
    service in use right now (a name or a host), also when nothing is configured."""
    env = os.environ if env is None else env
    out = []

    # T2470: Esri wins when both are set, as in router_map_tiles.provider().
    using = ("Esri World Imagery" if _v(env, "ESRI_MAP_API_KEY")
             else "Google Map Tiles" if _v(env, "GOOGLE_MAP_TILES_API_KEY") else "")
    out.append(_item("satellite", ON if using else OFF, () if using else ("ESRI_MAP_API_KEY",), using, bool(using)))

    name = _v(env, "GEO_PROVIDER").lower()
    own = _host(_v(env, "NOMINATIM_URL"))
    free = own or "nominatim.openstreetmap.org"
    if name in KEYED_GEOCODERS and _v(env, "GEO_API_KEY"):
        out.append(_item("geocoding", ON, (), name, True))
    elif name in KEYED_GEOCODERS:
        # router_geo falls back to Nominatim; without this row nobody would know.
        out.append(_item("geocoding", PARTIAL, ("GEO_API_KEY",), free, True))
    elif name not in ("", "nominatim"):
        out.append(_item("geocoding", PARTIAL, ("GEO_PROVIDER",), free, True))
    else:
        out.append(_item("geocoding", ON if own else BUILTIN, (), free, True))

    own = _host(_v(env, "OSRM_URL"))
    out.append(_item("routing", ON if own else BUILTIN, (), own or "router.project-osrm.org", True))

    key = "ANTHROPIC_API_KEY"
    on = bool(_v(env, key))
    out.append(_item("ai", ON if on else OFF, () if on else (key,), "Anthropic" if on else "", on))

    out.append(_mail(env))

    hosts = webhook_hosts(env)
    if hosts:
        secret = bool(_v(env, "N8N_WEBHOOK_SECRET"))
        out.append(_item("n8n", ON if secret else PARTIAL, () if secret else ("N8N_WEBHOOK_SECRET",), ", ".join(hosts), True))
    else:
        out.append(_item("n8n", OFF, ("N8N_WEBHOOK_HOSTS", "N8N_WEBHOOK_SECRET")))

    bot = bool(_v(env, "TELEGRAM_BOT_TOKEN"))
    chat = bool(_v(env, "SECURITY_ALERT_CHAT_ID") or _v(env, "TELEGRAM_REPORT_CHAT_ID"))
    missing = [n for n, ok in (("TELEGRAM_BOT_TOKEN", bot), ("TELEGRAM_REPORT_CHAT_ID", chat)) if not ok]
    out.append(_item("telegram", ON if bot and chat else PARTIAL if bot or chat else OFF, missing, testable=bot and chat))

    # These containers are Compose profiles, not variables the panel sees as on or off.
    for id_, using in (("pdf", "Gotenberg"), ("office", "LibreOffice"), ("cad", "Open CASCADE")):   # T2531
        if profile_on(id_, env):
            out.append(_item(id_, ON, (), using, True))
        else:
            out.append(_item(id_, OFF, ("COMPOSE_PROFILES",)))

    on = bool(_v(env, "GLITCHTIP_BACKEND_DSN"))
    out.append(_item("errors", ON if on else OFF, () if on else ("GLITCHTIP_BACKEND_DSN",)))
    return out


def _mail(env):
    """SMTP when it is set, else the webhook -- the order backend/mailer.py sends in."""
    smtp = mail_smtp.settings(env)
    url = _v(env, "EDABLO_MAIL_WEBHOOK_URL") or _v(env, "AUTOMATION_ALERT_WEBHOOK_URL")
    if smtp:
        using = "SMTP %s:%d" % (smtp["host"], smtp["port"])
        if smtp["problem"]:
            return _item("mail", PARTIAL, (smtp["problem"],), using)
    elif url and _host(url):
        using = "webhook %s" % _host(url)
    elif url:
        return _item("mail", PARTIAL, ("EDABLO_MAIL_WEBHOOK_URL",))
    else:
        return _item("mail", OFF, ("EDABLO_SMTP_HOST",))
    if not _v(env, "EDABLO_PUBLIC_URL"):
        # Without it an invitation has no address to link to and is not sent at all.
        return _item("mail", PARTIAL, ("EDABLO_PUBLIC_URL",), using, True)
    return _item("mail", ON, (), using, True)


def addresses(env=None):
    """What a person copies into n8n. Addresses only; tokens are made elsewhere. Empty
    when EDABLO_PUBLIC_URL is not set: an internal name would be copied and not work."""
    env = os.environ if env is None else env
    base = _v(env, "EDABLO_PUBLIC_URL").rstrip("/")
    return {
        "records": base + "/api/baserow/tables" if base else "",
        "form_links": base + "/api/automation/public-links" if base else "",
        "secret_header": SECRET_HEADER,
    }


def docs_url(image):
    """The manual chapter in the public repository, which is named like the image
    (ghcr.io/<owner>/<repo> is built from github.com/<owner>/<repo>)."""
    return "https://github.com/%s/blob/main/docs/manual/en/administration/integrations.md" % image.split("/", 1)[1]
