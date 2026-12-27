# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/proxy_address.py -- T2594: the address of an installation that is set up in the
# browser, and the configuration of the proxy (Caddy) that serves it.
#
# Such an installation starts without a domain and without anybody having typed its
# address. This module finds out under which addresses the server can be reached over
# HTTPS, writes the proxy's configuration for them, and says which one to use:
#
#   1. the address the owner opened the setup page at, once they confirmed it there with
#      the setup code: a bare IP (a short-lived certificate: Let's Encrypt issues them for
#      IP addresses) or a name. When no certificate authority answers, the proxy's own
#      certificate, which a browser warns about.
#   2. names the owner adds: their own domain.
#   EDABLO_ADDRESS (comma-separated names or IPs) replaces both: the owner's own word.
#   EDABLO_TLS=external: another proxy in front ends HTTPS; ours serves plain HTTP to it.
#   EDABLO_TLS=passthrough: another proxy in front holds the ports 80 and 443 and hands the
#   HTTPS connection on unopened (selfhosted/easy/traefik). Ours keeps the certificates, so
#   everything here works as without it, with two differences: port 80 is never ours (the
#   certificate authority has to ask on 443), and who is calling is told by the PROXY header.
#
# NOTHING IS LEARNED FROM A REQUEST THAT DOES NOT CARRY THE SETUP CODE. A container does
# not know its host's public address, and the Host header, which would tell, is whatever
# the caller writes. Calling the address and expecting our own answer back proves nothing
# about it: a stranger's server can ask ours for that answer and pass it on. Therefore:
#   * until the owner confirms an address the proxy serves the setup page over HTTPS on
#     EVERY host with its own certificate. The page finds that by itself (the same host it
#     was opened at, with https://), so the server never has to say where to go;
#   * confirm() is reached only with the setup code (setup_room.py), over HTTPS. Only then
#     is the Host written down, put into the proxy's configuration and told to a page;
#   * the server's reverse DNS name is a hint shown to the owner, never adopted: a name an
#     earlier customer of the provider left behind still points here, and is theirs to move;
#   * the owner's domain is added with the code and only when it resolves to this server;
#   * every name and IP is checked against a strict pattern before it is written into the
#     proxy's configuration.
#
# The proxy's security headers and its "Reconnecting" page are not copied here: they are
# cut out of selfhosted/Caddyfile each time the configuration is written.
#
# IMPORT RULE (bootstrap.py): the standard library only.
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import socket
import ssl
import threading
import time
import urllib.error
import urllib.request

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAME_RE = re.compile(r"^(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]$")
MAX_NAMES = 5
HEAD_START_S = 45       # how long a host name may take before the bare IP is used instead
UNTRUSTED_AFTER_S = 90  # how long to wait for a trusted certificate before settling for less

TRUSTED, UNTRUSTED, PENDING, EXTERNAL = "trusted", "untrusted", "pending", "external"


def _ip(text):
    try:
        return ipaddress.ip_address(text)
    except ValueError:
        return None


def clean_name(text) -> str:
    """A host name fit for the proxy's configuration, or ""."""
    s = (text or "").strip().lower().rstrip(".")
    if _ip(s) is not None or not NAME_RE.match(s):
        return ""
    return s


def clean_ip(text) -> str:
    """A public IP address in its canonical form, or ""."""
    ip = _ip((text or "").strip().strip("[]"))
    if ip is None or not ip.is_global or ip.is_multicast:
        return ""
    return str(ip)


def _url_host(host: str) -> str:
    return f"[{host}]" if ":" in host else host


def host_of(header: str) -> str:
    """The host of a Host header, without its port; "" when it is not a plain host."""
    h = (header or "").strip().lower()
    if len(h) > 260 or not re.fullmatch(r"[a-z0-9.:\[\]-]+", h):
        return ""
    if h.startswith("["):
        end = h.find("]")
        return h[1:end] if end > 0 else ""
    if h.count(":") == 1:
        h = h.split(":")[0]
    return h


def _resolve(name: str) -> list[str]:
    try:
        return sorted({i[4][0] for i in socket.getaddrinfo(name, None, proto=socket.IPPROTO_TCP)})
    except (OSError, UnicodeError):
        return []


def _reverse(ip: str) -> str:
    try:
        return socket.gethostbyaddr(ip)[0]
    except (OSError, UnicodeError):
        return ""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _fetch(url: str, verify: bool = True, timeout: float = 4.0) -> str:
    """The first bytes of a GET. Raises ssl.SSLCertVerificationError for a certificate
    that is not trusted, OSError for everything else. No redirects, no proxy settings."""
    ctx = ssl.create_default_context()
    if not verify:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect(),
                                         urllib.request.HTTPSHandler(context=ctx))
    try:
        with opener.open(urllib.request.Request(url, headers={"User-Agent": "edablo-setup"}), timeout=timeout) as r:
            return r.read(200).decode("ascii", "replace")
    except urllib.error.HTTPError:
        return ""                           # an answer came back; what it says does not matter here
    except urllib.error.URLError as e:
        if isinstance(e.reason, ssl.SSLCertVerificationError):
            raise e.reason from None
        raise OSError(str(e.reason)) from None


def caddy_snippets(path: str = "") -> str:
    """The part of selfhosted/Caddyfile every site shares: (edablo) and (mcp)."""
    path = path or os.environ.get("EDABLO_CADDYFILE_SRC") or os.path.join(_ROOT, "selfhosted", "Caddyfile")
    with open(path, encoding="utf-8") as f:
        text = f.read()
    start = text.find("\n(edablo) {")
    end = text.find("\n{$EDABLO_DOMAIN} {")
    if start < 0 or end < start or "\n(mcp) {" not in text[start:end]:
        raise RuntimeError(f"{path}: the shared part (edablo), (mcp) was not found")
    return text[start + 1:end].rstrip() + "\n"


# Where a proxy on this server calls from. Its PROXY header is believed, nobody else's.
_NEAR = "127.0.0.0/8 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 ::1/128 fc00::/7"
_GLOBAL_LOG = """\tlog default {
\t\tformat filter {
\t\t\twrap json
\t\t\trequest>uri regexp "(/mcp|/api/webhooks)/[^/?]+" "${1}/[hidden]"
\t\t}
\t}
"""


class Address:
    def __init__(self, state_dir, proxy_dir, *, env=None, resolve=_resolve, reverse=_reverse,
                 fetch=_fetch, clock=time.monotonic, log=print):
        env = os.environ if env is None else env
        self.state_path = os.path.join(state_dir, "address.json")
        self.proxy_dir = proxy_dir
        self.resolve, self.reverse, self.fetch, self.clock, self.log = resolve, reverse, fetch, clock, log
        tls = (env.get("EDABLO_TLS") or "").strip().lower()
        self.external, self.passthrough = tls == "external", tls == "passthrough"
        self.fixed = []
        for part in (env.get("EDABLO_ADDRESS") or "").split(","):
            part = part.strip().lower()
            if not part:
                continue
            ok = "localhost" if part == "localhost" else (clean_name(part) or
                                                          (str(_ip(part.strip("[]"))) if _ip(part.strip("[]")) else ""))
            if ok:
                self.fixed.append(ok)
            else:
                log(f"EDABLO_ADDRESS: {part[:60]!r} is not a host name or an IP address: not used")
        self._key = secrets.token_bytes(32)
        self._lock = threading.RLock()
        self._trust: dict[str, str] = {}
        self._written_at = None
        self._thread = None
        self._stop = threading.Event()
        self.state = {"ip": "", "names": [], "suggest": "", "primary": ""}
        try:
            with open(self.state_path, encoding="utf-8") as f:
                saved = json.load(f)
            if saved.get("confirmed") is True:      # written by confirm() only
                self.state["ip"] = clean_ip(saved.get("ip"))
                self.state["names"] = [n for n in map(clean_name, saved.get("names") or []) if n][:MAX_NAMES]
                self.state["suggest"] = clean_name(saved.get("suggest"))
                self.state["primary"] = str(saved.get("primary") or "")
        except (OSError, ValueError, AttributeError):
            pass   # silent-ok: no saved address yet (a first start), the defaults above stand

    # ── what is served ───────────────────────────────────────────────────────
    def hosts(self) -> list[str]:
        """Every address the proxy serves, the preferred one first."""
        with self._lock:
            if self.fixed:
                return list(self.fixed)
            return list(self.state["names"]) + ([self.state["ip"]] if self.state["ip"] else [])

    @property
    def unconfirmed(self) -> bool:
        """True while the owner still has to confirm the address on the setup page."""
        return bool(self.proxy_dir) and not self.external and not self.hosts()

    def _save(self):
        os.makedirs(os.path.dirname(self.state_path), exist_ok=True)
        tmp = self.state_path + ".new"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(dict(self.state, confirmed=True), f)
        os.replace(tmp, self.state_path)

    def render(self) -> str:
        """The proxy's whole configuration for the current addresses."""
        hosts = self.hosts()
        out = ["# Written by the panel (backend/proxy_address.py). Changes made here are lost.", "{"]
        out.append(_GLOBAL_LOG.rstrip("\n"))
        if self.external:
            # The proxy in front tells us whether the visitor came over HTTPS.
            out.append("\tservers {\n\t\ttrusted_proxies static private_ranges\n\t}")
        elif self.passthrough:
            out.append("\tservers :443 {\n\t\tlistener_wrappers {\n\t\t\tproxy_protocol {\n"
                       f"\t\t\t\ttimeout 5s\n\t\t\t\tallow {_NEAR}\n\t\t\t}}\n\t\t\ttls\n\t\t}}\n\t}}")
        if self.external:
            pass
        elif hosts:
            # A browser that opens an IP address names no host in the TLS handshake.
            out.append(f"\tdefault_sni {next((h for h in hosts if _ip(h)), hosts[0])}")
        else:
            # Whatever host was asked for gets the one certificate the proxy makes itself.
            out.append("\tdefault_sni localhost\n\tfallback_sni localhost")
        out.append("}\n")
        out.append(caddy_snippets())
        if self.external:
            out.append(":80 {\n\timport mcp\n\timport edablo\n}")
            return "\n".join(out) + "\n"
        if not hosts:
            # No address is confirmed yet. Over plain HTTP the setup page can only be read (it
            # leads to https:// on the same host); HTTPS answers on every host.
            out.append("http:// {\n\t@read method GET HEAD\n\thandle @read {\n\t\treverse_proxy panel:8080\n\t}\n"
                       "\thandle {\n\t\trespond 405\n\t}\n}\n")
            out.append("https://localhost, https:// {\n\ttls internal\n\timport mcp\n\timport edablo\n}")
            return "\n".join(out) + "\n"
        for h in hosts:
            if h == "localhost":
                out.append("https://localhost {\n\timport mcp\n\timport edablo\n}\n")
                continue
            opts = ["profile shortlived"] if _ip(h) else []
            if self.passthrough:
                opts.append("disable_http_challenge")      # port 80 belongs to the proxy in front
            issuer = "issuer acme" + (" {\n" + "".join(f"\t\t\t{o}\n" for o in opts) + "\t\t}" if opts else "")
            out.append(f"https://{_url_host(h)} {{\n\ttls {{\n\t\t{issuer}\n\t\tissuer internal\n\t}}\n"
                       "\timport mcp\n\timport edablo\n}\n")
        return "\n".join(out)

    def write(self) -> bool:
        """Write the configuration where the proxy reads it. False when there is no such
        place (the installation has its own proxy)."""
        if not self.proxy_dir:
            return False
        text = self.render()
        path = os.path.join(self.proxy_dir, "Caddyfile")
        try:
            with open(path, encoding="utf-8") as f:
                if f.read() == text:
                    return True
        except OSError:
            pass   # silent-ok: not written yet
        with open(path + ".new", "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(path + ".new", path)
        with self._lock:
            self._written_at = self.clock()
            self._trust = {}
        return True

    # ── the address the owner confirms ───────────────────────────────────────
    def echo(self, n: str) -> str:
        return hmac.new(self._key, n.encode("ascii"), hashlib.sha256).hexdigest()

    def _leads_here(self, ip: str) -> bool:
        """Whether <ip> ends at this server. It tells a content network's address from
        the server's own; it is NO protection (a stranger's server can pass our answer on)."""
        n = secrets.token_hex(16)
        try:
            # A proxy in front answers plain HTTP itself, with a redirect.
            scheme = "https" if self.passthrough else "http"
            got = self.fetch(f"{scheme}://{_url_host(ip)}/api/setup/echo?n={n}", verify=False)
        except (OSError, ValueError):
            return False
        return hmac.compare_digest(got.strip().encode("ascii", "replace"), self.echo(n).encode("ascii"))

    def confirm(self, host_header: str):
        """The owner confirms the address the setup page is open at. ONLY for a caller who
        has shown the setup code over HTTPS (setup_room.py checks both).
        -> (ok, {"error"} | {})."""
        if not self.unconfirmed:
            return True, {}
        host = host_of(host_header)
        ip, name = clean_ip(host), clean_name(host)
        if not ip and not name:
            return False, {"error": f"This page is open at {host[:60] or 'an unknown address'}, which other computers "
                                    "cannot reach. Open it at the public address of your server, or set "
                                    "EDABLO_ADDRESS in the compose file."}
        if name:
            ip = next((c for c in map(clean_ip, self.resolve(name)[:4]) if c and self._leads_here(c)), "")
        ptr = clean_name(self.reverse(ip)) if ip else ""
        if ptr == name or (ptr and ip not in self.resolve(ptr)):
            ptr = ""
        with self._lock:
            if not self.unconfirmed:
                return True, {}
            self.state.update(ip=ip, names=[name] if name else [], suggest=ptr)
            self._save()
        self.log(f"the owner confirmed the address {name or ip}: getting a certificate")
        self.write()
        return True, {}

    def add_domain(self, name: str):
        """The owner's own domain (the caller has checked the setup code).
        -> (ok, {"error" | "url", "ready"})."""
        clean = clean_name(name)
        if not clean:
            return False, {"error": "That is not a domain name. Write it like panel.example.com"}
        if self.fixed or self.external:
            return False, {"error": "This installation's address is set in its compose file (EDABLO_ADDRESS)."}
        with self._lock:
            ip, names = self.state["ip"], list(self.state["names"])
        if not ip:
            return False, {"error": "The IP address of this server is not known, so the record cannot be checked. "
                                    "Set EDABLO_ADDRESS in the compose file to your domain."}
        if clean not in names:
            found = self.resolve(clean)
            if ip not in found:
                where = ", ".join(found[:3]) if found else "nowhere yet"
                return False, {"error": f"{clean} points to {where}, not to this server ({ip}). "
                                        "A new DNS record can take some minutes to be seen."}
            if len(names) >= MAX_NAMES:
                return False, {"error": "This installation already has several names."}
            with self._lock:
                self.state["names"] = [clean] + names
                self._save()
            self.log(f"{clean} added as an address of this installation")
            self.write()
        ready = self._check(clean) == TRUSTED
        if ready:
            with self._lock:
                self.state["primary"] = f"https://{clean}"
                self._save()
        return True, {"url": f"https://{clean}", "ready": ready}

    # ── which address works ──────────────────────────────────────────────────
    def _check(self, host: str) -> str:
        url = f"https://{_url_host(host)}/api/setup/echo?n={'0' * 32}"
        try:
            self.fetch(url, verify=True)
            state = TRUSTED
        except ssl.SSLCertVerificationError:
            try:
                self.fetch(url, verify=False)
                state = UNTRUSTED
            except (OSError, ValueError):
                state = PENDING
        except (OSError, ValueError):
            state = PENDING
        with self._lock:
            self._trust[host] = state
        return state

    def probe(self) -> None:
        if self.external:
            return
        for h in self.hosts():
            self._check(h)

    def status(self) -> dict:
        """What the setup page needs: the confirmed address, whether a browser will trust it,
        and whether the owner still has to confirm one."""
        hosts = self.hosts()
        with self._lock:
            trust, written = dict(self._trust), self._written_at
            out = {"url": "", "trust": PENDING if hosts else "", "ip": self.state["ip"],
                   "suggest": self.state["suggest"], "confirm": self.unconfirmed}
        if self.external:
            return dict(out, url=f"https://{_url_host(hosts[0])}" if hosts else "", trust=EXTERNAL)
        age = 1e9 if written is None else self.clock() - written
        good = [h for h in hosts if trust.get(h) == TRUSTED]
        if good:
            # A host name is preferred; the bare IP is taken when the name is not ready in time.
            pick = good[0] if (good[0] == hosts[0] or age >= HEAD_START_S) else ""
            if pick:
                return dict(out, url=f"https://{_url_host(pick)}", trust=TRUSTED)
            return out
        weak = [h for h in hosts if trust.get(h) == UNTRUSTED]
        if weak and (age >= UNTRUSTED_AFTER_S or all(h == "localhost" for h in hosts)):
            return dict(out, url=f"https://{_url_host(weak[0])}", trust=UNTRUSTED)
        if hosts:
            out["url"] = f"https://{_url_host(hosts[0])}"
        return out

    def settle(self) -> str:
        """Remember the address that works now as the installation's public address."""
        if not self.external:
            self.probe()
        s = self.status()
        if not self.fixed and s["url"] and (s["trust"] in (TRUSTED, EXTERNAL) or not self.state["primary"]):
            with self._lock:
                self.state["primary"] = s["url"]
                self._save()
        return self.public_url()

    def public_url(self) -> str:
        """The address for links in e-mails. EDABLO_ADDRESS wins over what an earlier start
        remembered: it is how an owner moves an installation to a domain."""
        hosts = self.hosts()
        with self._lock:
            primary = self.state["primary"]
        if primary.startswith("https://") and not self.fixed and host_of(primary[8:]) in hosts:
            return primary
        return f"https://{_url_host(hosts[0])}" if hosts else ""

    def start(self) -> None:
        if self._thread or self.external:
            return
        self._stop.clear()

        def loop():
            while not self._stop.wait(3):
                try:
                    self.probe()
                except Exception as e:   # noqa: BLE001 -- the page only loses an answer; try again
                    self.log(f"address check failed ({type(e).__name__})")

        self._thread = threading.Thread(target=loop, name="address-probe", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread = None
