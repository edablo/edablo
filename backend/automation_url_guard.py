# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/automation_url_guard.py -- T2407: where an automation "HTTP request"
# step may point, checked when the step is SAVED.
#
# The step runs inside Baserow, from the production box. At run time Baserow
# already refuses private, loopback and link-local addresses on EVERY hop,
# redirects included (integrations/utils.send_http_request -> advocate, with
# BASEROW_INTEGRATIONS_ALLOW_PRIVATE_ADDRESS unset; checked on production 2026-12-17).
# What it does not refuse is OUR public hosts and IPs, ports other than 80/443
# and user:password@ -- and it only says so after the step has run. This guard
# answers at save time, with a sentence, using the same deny lists as tenant
# webhooks (webhook_url_guard) plus one allowance: the "Send email (edablo)"
# step, which posts to the company's OWN panel host at /api/automations/email.
#
# The URL is a Baserow formula. A fixed address ('https://x/y') is checked
# whole. One built from row data must START with a fixed scheme://host/ so the
# host is known now (concat('https://api.x.com/items/', get('...')) passes);
# an address whose host comes from data is refused. LIVE 2026-12-17: every
# non-deleted HTTP step is a fixed mail-route address, none built from data.
import ipaddress
import re
from urllib.parse import urlsplit

from fastapi import HTTPException

from . import webhook_url_guard as _wug
from .ssrf_guard import _resolve
from .webhook_address import plain_host, text_refusal   # T2671

EMAIL_PATH = "/api/automations/email"
_PORTS = (None, 80, 443)
_LIT = re.compile(r"""\s*'((?:[^'\\]|\\.)*)'""", re.S)
_CONCAT = re.compile(r"\s*concat\s*\(", re.I)


class StepUrlRefused(ValueError):
    """str() is the user-facing reason."""


def _unquote(s):
    """As the engine reads it: only an escaped quote is unescaped, any other backslash stays."""
    return s.replace("\\'", "'")


def url_prefix(field):
    """(fixed_text, whole) for a service url field: the literal text the address
    starts with, and whether that text IS the whole address."""
    if isinstance(field, dict):
        formula = field.get("formula")
        mode = (field.get("mode") or "simple").lower()
    else:
        formula, mode = field, "simple"
    formula = "" if formula is None else str(formula)
    if mode == "raw":
        return formula, True
    if not formula.strip():
        return "", True
    m = _LIT.match(formula)
    if m and not formula[m.end():].strip():
        return _unquote(m.group(1)), True
    c = _CONCAT.match(formula)
    if c:
        m = _LIT.match(formula, c.end())
        if m:
            return _unquote(m.group(1)), False
    return "", False


def _origin(parts):
    scheme = (parts.scheme or "").lower()
    return (scheme, (parts.hostname or "").lower().rstrip("."),
            parts.port or {"https": 443, "http": 80}.get(scheme))


def _own_email_route(parts, own_base):
    """T2458 (R2-01): the whole origin -- scheme, host AND port -- of the company's own
    panel. Only the host used to be compared, so any port of our server passed."""
    if (parts.path or "").rstrip("/") != EMAIL_PATH or not own_base:
        return False
    try:
        return _origin(parts) == _origin(urlsplit(own_base))
    except ValueError:
        return False


def check_step_url(field, own_base=None, resolve=None):
    """Raise StepUrlRefused when the step may not call this address."""
    text, whole = url_prefix(field)
    if whole and not text.strip():
        return                                       # step not filled in yet
    text = text.strip()
    if len(text) > 2000:
        raise StepUrlRefused("The address of the HTTP step is too long.")
    why = text_refusal(text)
    if why:
        raise StepUrlRefused("The address of the HTTP step " + why)
    m = re.match(r"^([A-Za-z][A-Za-z0-9+.-]*)://([^/?#]*)([/?#]|$)", text)
    if not m or (not whole and not m.group(3)):
        raise StepUrlRefused(
            "The address of the HTTP step must start with a fixed https://host/ "
            "- only the path and the query may come from row data.")
    try:
        p = urlsplit(text)
        port = p.port
    except ValueError:
        raise StepUrlRefused("The address of the HTTP step is not a valid address.")
    if (p.scheme or "").lower() not in ("http", "https"):
        raise StepUrlRefused("The address of the HTTP step must start with https:// or http://.")
    if p.username is not None or p.password is not None or "@" in (p.netloc or ""):
        raise StepUrlRefused("The address of the HTTP step may not contain a user name or "
                             "password (user:password@host). Send credentials in a header instead.")
    # T2448: our own mail step is exempt BEFORE the port check (the panel host may carry a port).
    host = (p.hostname or "").lower().rstrip(".")
    if not host:
        raise StepUrlRefused("The address of the HTTP step has no host name.")
    if whole and _own_email_route(p, own_base):
        return
    if port not in _PORTS:
        raise StepUrlRefused("The address of the HTTP step must use the standard port "
                             "(443 or 80), not %s." % port)
    bad = "This address is not allowed in an HTTP step: "
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError:
        raise StepUrlRefused("The address of the HTTP step has an invalid host name.")
    if host in _wug._LOCAL_NAMES or host.endswith(_wug._LOCAL_SUFFIXES):
        raise StepUrlRefused(bad + "it points at a local host name.")
    if _wug._host_is_ours(host):
        raise StepUrlRefused(bad + "%s belongs to edablo infrastructure. "
                             "To send mail use the step Send email (edablo)." % host)
    literal = True
    try:
        addrs = [ipaddress.ip_address(host.strip("[]"))]
    except ValueError:
        literal = False
        if not plain_host(host):
            raise StepUrlRefused("The address of the HTTP step has an invalid host name.")
        try:
            addrs = (resolve or _resolve)(host)
        except (OSError, UnicodeError):
            addrs = []
        if not addrs:
            raise StepUrlRefused("The host %s of the HTTP step could not be resolved. "
                                 "Check the address." % host)
    for a in addrs:
        try:
            ip = ipaddress.ip_address(str(a).split("%", 1)[0])
        except ValueError:
            raise StepUrlRefused(bad + "its host resolved to an unreadable address.")
        why = _wug._ip_refusal(ip, literal)
        if why:
            raise StepUrlRefused(bad + "%s - %s." % (host, why))


def own_base_of(tenant_id):
    """The company's own panel address (where its mail step posts), or None."""
    if not tenant_id:
        return None
    from .router_public_form import _base_url_for
    try:
        return _base_url_for(tenant_id)
    except Exception as exc:          # the mail allowance only; every other rule still applies
        print(f"[T2407] own base url unknown for {tenant_id}: {exc}")
        return None


def require_step_url(service, tenant_id, resolve=None):
    """Router helper: a service dict that carries `url` is checked, else nothing.
    422 in the panel's {code, params} shape."""
    if not isinstance(service, dict) or "url" not in service:
        return
    try:
        check_step_url(service.get("url"), own_base=own_base_of(tenant_id), resolve=resolve)
    except StepUrlRefused as exc:
        raise HTTPException(422, {"code": "backend_generic", "params": {"message": str(exc)}})
