# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/subdomain_rules.py -- which subdomain a tenant may claim (T106).
#
# Moved out of router_provision.py VERBATIM in T2286: it is the one block there
# that reads nothing from the router (its only inputs are `sub` and the registry),
# and its own comment already called it the "single source ... a self-service
# availability check can reuse" -- which a private name inside a router is not.
import re

from fastapi import HTTPException

from .tenant_manager import tenant_for_subdomain

# T106: subdomain availability hardening (esp. future self-service, where an
# untrusted user picks the name). Beyond "not a duplicate" a tenant subdomain must
# be a valid host label AND must not collide with platform infrastructure. Single
# source of the rules so a self-service availability check can reuse it.
# DNS host label: a-z 0-9 and hyphens, 1-63 chars, no leading/trailing hyphen
# (_safe_tenant already lower-cases + strips to [a-z0-9_-], but '_' is not valid in
# a hostname and would yield an unreachable host, so we reject it here).
_HOSTLABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")

# Labels that must never become a tenant subdomain:
#  * www / dev        -> T104 system labels; served by the apex / dev Caddy blocks,
#                        not the tenant wildcard.
#  * baserow / errors -> dedicated Caddy blocks routing to OTHER backends (Baserow,
#                        GlitchTip); such a subdomain would never reach the app.
#  * edablo            -> the control-plane tenant.
#  * the rest         -> infrastructure / protocol / product / phishing-sensitive
#                        labels reserved up front so self-service can never claim
#                        them or shadow a future platform host.
# (dev/edablo are also real registry rows so uniqueness would catch them too;
# listing them here gives a clearer 'reserved' message and keeps them reserved even
# if a row is ever removed.)
_RESERVED_SUBDOMAINS = frozenset({
    "www", "dev", "edablo", "baserow", "errors",
    "api", "app", "admin", "administrator", "root", "system", "sys", "internal",
    "private", "public", "secure", "security", "auth", "login", "logout", "signin",
    "signup", "register", "sso", "oauth", "account", "accounts", "console",
    "dashboard", "portal", "panel", "webhook", "webhooks", "callback",
    "mail", "email", "smtp", "imap", "pop", "pop3", "webmail", "mx", "ns", "ns1",
    "ns2", "dns", "noreply", "no-reply", "postmaster", "hostmaster", "webmaster",
    "abuse", "autodiscover", "autoconfig", "cpanel",
    "db", "database", "postgres", "postgresql", "redis", "cache", "storage",
    "static", "assets", "cdn", "media", "files", "upload", "uploads", "backup",
    "status", "health", "monitor", "monitoring", "metrics", "grafana",
    "prometheus", "sentry", "glitchtip", "n8n", "mcp", "chrome", "vpn", "ssh",
    "git", "ci", "cd", "deploy", "build",
    "staging", "stage", "test", "testing", "demo", "sandbox", "beta", "alpha",
    "preview", "prod", "production", "development", "docs", "documentation",
    "help", "support", "blog", "news", "shop", "store", "billing", "pay",
    "payment", "payments", "checkout", "invoice", "info", "contact", "about",
    "legal", "privacy", "terms", "tos",
})


def ensure_subdomain_available(sub: str) -> None:
    """Raise HTTPException unless `sub` is a valid, unclaimed, non-reserved host
    label the tenant wildcard (*.<root>) can actually serve (T106). SINGLE source of
    the subdomain rules -- a future self-service availability check reuses this. `sub`
    is already lower-cased + charset-stripped by _safe_tenant. Uniqueness is checked
    INCLUDING suspended tenants: a suspended tenant keeps its host reserved."""
    if len(sub) < 2:
        raise HTTPException(400, "Subdomain must be at least 2 chars (a-z, 0-9, hyphen)")
    if not _HOSTLABEL_RE.match(sub):
        raise HTTPException(400, "Subdomain must be a valid host label: a-z, 0-9 and hyphens only, no leading or trailing hyphen")
    if sub in _RESERVED_SUBDOMAINS:
        raise HTTPException(409, "This subdomain is reserved and cannot be used")
    if tenant_for_subdomain(sub, include_inactive=True):
        raise HTTPException(409, "Subdomain already in use")
