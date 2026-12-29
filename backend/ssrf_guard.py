# SPDX-License-Identifier: AGPL-3.0-or-later
"""SSRF guard for URL-based uploads (T138, audit 2026-07-10 finding A3).

POST /api/upload-from-url hands a user-supplied URL to Baserow, which then
fetches it SERVER-SIDE from inside the Docker network -- where Postgres,
n8n, GlitchTip and the Baserow admin API live. Before T138 the panel only
checked `startswith http(s)://`, so an authenticated user could point
Baserow at internal services or the cloud-metadata endpoint
(169.254.169.254).

This module rejects the plainly-internal targets before the URL ever
reaches Baserow: non-http(s) schemes, non-default ports, and any hostname
that resolves to a private / loopback / link-local / reserved / otherwise
non-public address. Scope is deliberately modest: DNS rebinding is out of
scope (Baserow re-resolves on its own fetch anyway); this is a blocklist
for obvious internal URLs, not a full egress proxy.
"""
import ipaddress
import socket
from urllib.parse import urlsplit

_ALLOWED_SCHEMES = {"http", "https"}
_ALLOWED_PORTS = {None, 80, 443}


def _ip_is_public(ip_str: str) -> bool:
    """True if the address is plausibly a public internet host."""
    try:
        ip = ipaddress.ip_address(ip_str.split("%", 1)[0])  # strip v6 zone id
    except ValueError:
        return False
    if (ip.is_private or ip.is_loopback or ip.is_link_local
            or ip.is_reserved or ip.is_multicast or ip.is_unspecified):
        return False
    # Belt-and-braces: is_global additionally rejects shared address space
    # (100.64.0.0/10, CGNAT) and other non-routable oddities.
    return ip.is_global


def _resolve(host: str):
    """Every IP the hostname resolves to (A + AAAA). Raises socket.gaierror.
    Split out so tests can monkeypatch it (no network in CI)."""
    infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    return [info[4][0] for info in infos]


def check_public_url(url: str):
    """None if the URL looks like a safe public target, otherwise a short
    human-readable rejection reason (safe to echo back in a 400)."""
    if "\\" in (url or ""):   # T2719: urlsplit and the HTTP library read a backslash differently
        return "A URL may not contain a backslash"
    try:
        parts = urlsplit(url or "")
    except ValueError:
        return "Malformed URL"
    if parts.scheme.lower() not in _ALLOWED_SCHEMES:
        return "Only http:// and https:// URLs are allowed"
    try:
        port = parts.port
    except ValueError:
        return "Invalid port"
    if port not in _ALLOWED_PORTS:
        return "Only default ports (80/443) are allowed"
    host = parts.hostname
    if not host:
        return "URL has no host"
    try:
        ips = _resolve(host)
    except (socket.gaierror, UnicodeError, OSError):
        return "Host could not be resolved"
    if not ips:
        return "Host could not be resolved"
    if any(not _ip_is_public(ip) for ip in ips):
        return "URL resolves to a private or non-public address"
    return None
