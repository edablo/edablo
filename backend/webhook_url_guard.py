# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/webhook_url_guard.py -- T2324: where a TENANT-defined webhook may point.
#
# WHY. A tenant owner (or designer) creates table webhooks through the panel
# (router_rawwebhooks.py -> Baserow). Baserow delivers them from the production
# box, i.e. from OUR address -- so a webhook aimed at n8n.example.com,
# baserow.example.com, the docker bridge (172.18.0.1) or localhost is a request
# our infrastructure makes on a customer's behalf (SSRF). 2026-12-06 a bot
# probed two Northwind n8n webhooks; since then they require X-EDABLO-Secret, which the
# panel adds ONLY to Northwind-defined calls (router_actions.py, host allowlist
# N8N_WEBHOOK_HOSTS). Tenant webhooks never carry it -- and this guard keeps
# them off our hosts as well.
#
# This is the OPPOSITE of router_actions._allowed_hosts(): that one is an
# allowlist for calls Northwind defines; this one is a denylist for calls the
# customer defines. They must stay two predicates.
#
# Rules (brief 2026-12-06, ticket T2324):
#   * https only, port 443, no user:password@ (T2434);
#   * host not one of ours: TENANT_WEBHOOK_DENY_DOMAINS, the panel's own public host
#     and every subdomain, plus the hosts in N8N_WEBHOOK_HOSTS, plus
#     localhost-style names;
#   * no address -- literal or resolved -- that is one of our two server addresses or is
#     not globally routable (private, loopback, link-local, CGNAT, docker,
#     ULA fc00::/7, IPv4-mapped forms of all of those);
#   * a name that does not resolve is refused (nothing to check = no pass).
# Extend without a code change: TENANT_WEBHOOK_DENY_DOMAINS and
# TENANT_WEBHOOK_DENY_IPS (comma-separated) are ADDED to the defaults.
#
# Redirects: the panel itself never follows one for a tenant webhook (it sends
# none -- Baserow does). Delivery, and with it redirect handling and the
# re-resolution at send time, happens inside Baserow; its own guard there is
# BASEROW_WEBHOOKS_IP_BLACKLIST / ALLOW_PRIVATE_ADDRESS, which belongs to the
# server channel (see T2324).

import ipaddress
import os
import socket
from urllib.parse import urlparse, urlsplit

from .edablo_mode import is_self_hosted
from .scoped_cache import ScopedTTLCache
from .webhook_address import plain_host, text_refusal   # T2671

# The installation's own domains and addresses: TENANT_WEBHOOK_DENY_DOMAINS /
# TENANT_WEBHOOK_DENY_IPS (comma separated). Its public host is always refused.
_LOCAL_NAMES = ("localhost",)
_LOCAL_SUFFIXES = (".localhost", ".local", ".internal", ".localdomain", ".home.arpa")
_MAX_URL = 2000


class WebhookUrlRefused(ValueError):
    """The URL may not be used as a tenant webhook. str() is the user-facing reason."""


def _env_list(name):
    raw = os.getenv(name, "") or ""
    return [p.strip().lower().rstrip(".") for p in raw.split(",") if p.strip()]


def deny_domains():
    out = _env_list("TENANT_WEBHOOK_DENY_DOMAINS") + _env_list("PANEL_ROOT_DOMAIN")
    for var in ("EDABLO_PUBLIC_URL", "BASEROW_URL", "BASEROW_PUBLIC_URL"):
        own = (urlparse((os.getenv(var) or "").strip()).hostname or "").lower()
        if own:
            out.append(own)
    # The hosts webhook buttons call are the operator's. Self-hosted they are the owner's
    # own n8n, which table webhooks are FOR: refusing it there would make one half of the
    # n8n connection forbid the other. The address rules below still apply.
    if not is_self_hosted():
        out += _env_list("N8N_WEBHOOK_HOSTS")
    return tuple(dict.fromkeys(out))


def deny_ips():
    out = set()
    for raw in _env_list("TENANT_WEBHOOK_DENY_IPS"):
        try:
            out.add(ipaddress.ip_address(raw))
        except ValueError:
            continue
    return out


_own_fresh = ScopedTTLCache("own_ips", 300, maxsize=50)              # host -> {addresses}
_own_last = ScopedTTLCache("own_ips_last", 30 * 86400, maxsize=50)   # when the DNS fails


def _own_hosts():
    """The names this installation itself answers on, from its own settings."""
    out = []
    for name in ("EDABLO_PUBLIC_URL", "BASEROW_PUBLIC_URL", "BASEROW_URL"):
        try:
            out.append(urlsplit((os.getenv(name, "") or "").strip()).hostname or "")
        except ValueError:
            continue
    out += _env_list("PANEL_ROOT_DOMAIN") + _env_list("EDABLO_DOMAIN")
    if not is_self_hosted():
        out += _env_list("N8N_WEBHOOK_HOSTS")
    return [h for h in dict.fromkeys(x.lower().rstrip(".") for x in out) if h]


def own_ips():
    """T2458 (R2-21): the addresses of _own_hosts(), asked of the DNS every 5 minutes, so
    an installation that never filled TENANT_WEBHOOK_DENY_IPS still refuses itself. A
    failed lookup keeps the last answer."""
    out = set()
    for host in _own_hosts():
        known = _own_fresh.get(host)
        if known is None:
            try:
                known = {ipaddress.ip_address(a.split("%", 1)[0]) for a in _default_resolve(host, 443)}
                _own_last.put(host, known)
            except (OSError, UnicodeError, ValueError) as exc:
                print(f"[T2458] own host {host} not resolved: {type(exc).__name__}", flush=True)
                known = _own_last.get(host, set())
            _own_fresh.put(host, known)
        out |= known
    return out


def _host_is_ours(host):
    for d in deny_domains():
        if host == d or host.endswith("." + d):
            return True
    return False


def _ip_refusal(ip, literal=False):
    """None when the address is fine, else the reason. `literal`: the address itself was
    typed, not a name. Self-hosted, the owner's n8n may live on the same server as the
    panel (T2357), so there a NAME may lead to our own address; a typed address never."""
    if ip.version == 6 and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if ip in deny_ips():
        return "it points at an edablo server"
    if (literal or not is_self_hosted()) and ip in own_ips():
        return "it points at this server"
    if not ip.is_global or ip.is_multicast:
        return "it points at a private or internal network address (%s)" % ip
    return None


def _default_resolve(host, port):
    return [info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]


def check_tenant_webhook_url(url, resolve=None):
    """Raise WebhookUrlRefused when `url` may not be a tenant webhook; return the
    normalised host otherwise. `resolve(host, port) -> [ip strings]` is
    injectable for tests; the default does a real DNS lookup."""
    if not isinstance(url, str) or not url.strip():
        raise WebhookUrlRefused("The webhook URL is empty.")
    u = url.strip()
    if len(u) > _MAX_URL:
        raise WebhookUrlRefused("The webhook URL is too long.")
    why = text_refusal(u)
    if why:
        raise WebhookUrlRefused("The webhook URL " + why)
    try:
        p = urlparse(u)
        port = p.port
    except ValueError:
        raise WebhookUrlRefused("The webhook URL is not a valid address.")
    if (p.scheme or "").lower() != "https":
        raise WebhookUrlRefused("The webhook URL must start with https://.")
    # T2434: user:pass@host hides the real host from a reader and puts a
    # credential into Baserow's stored URL; a port other than 443 turns the
    # webhook into a port scanner of whatever the host resolves to. LIVE
    # 2026-12-17: 17 webhooks, all https on the default port, none with userinfo.
    if p.username is not None or p.password is not None or "@" in (p.netloc or ""):
        raise WebhookUrlRefused("The webhook URL may not contain a user name or password "
                                "(user:password@host). Send credentials in a header instead.")
    if port not in (None, 443):
        raise WebhookUrlRefused("The webhook URL must use the standard https port (443), not %s." % port)
    host = (p.hostname or "").lower().rstrip(".")
    if not host:
        raise WebhookUrlRefused("The webhook URL has no host name.")
    prefix = "This webhook URL is not allowed: "
    try:
        host_ascii = host.encode("idna").decode("ascii")
    except UnicodeError:
        raise WebhookUrlRefused("The webhook URL has an invalid host name.")

    try:
        literal = ipaddress.ip_address(host_ascii.strip("[]"))
    except ValueError:
        literal = None
    if literal is not None:
        why = _ip_refusal(literal, literal=True)
        if why:
            raise WebhookUrlRefused(prefix + why + ".")
        return host_ascii

    if not plain_host(host_ascii):
        raise WebhookUrlRefused("The webhook URL has an invalid host name.")
    if host_ascii in _LOCAL_NAMES or host_ascii.endswith(_LOCAL_SUFFIXES):
        raise WebhookUrlRefused(prefix + "it points at a local host name.")
    if _host_is_ours(host_ascii):
        raise WebhookUrlRefused(
            prefix + "%s belongs to edablo infrastructure. "
            "Point the webhook at your own service." % host_ascii)

    try:
        addrs = (resolve or _default_resolve)(host_ascii, port or 443)
    except (OSError, UnicodeError):
        addrs = []
    if not addrs:
        raise WebhookUrlRefused(
            "The webhook host %s could not be resolved. Check the address." % host_ascii)
    for a in addrs:
        try:
            ip = ipaddress.ip_address(str(a).split("%", 1)[0])
        except ValueError:
            raise WebhookUrlRefused(prefix + "its host resolved to an unreadable address.")
        why = _ip_refusal(ip)
        if why:
            raise WebhookUrlRefused(prefix + "%s - %s." % (host_ascii, why))
    return host_ascii


def http_refusal(exc):
    """The HTTPException the routers raise: 422 in the panel's {code, params}
    shape, so the existing client renders the sentence as-is."""
    from fastapi import HTTPException
    return HTTPException(422, {"code": "backend_generic", "params": {"message": str(exc)}})


def require_tenant_webhook_url(url, resolve=None):
    """Router helper: check, or raise the 422."""
    try:
        return check_tenant_webhook_url(url, resolve=resolve)
    except WebhookUrlRefused as exc:
        raise http_refusal(exc)
