# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2443 -- the two kinds of request that leave the server on somebody's word.

public_get      an address a PERSON typed. ssrf_guard.check_public_url asks the DNS
                whether the host is public; the connection then asked the DNS
                AGAIN, and a name that answers differently the second time (DNS
                rebinding) led inside: Postgres, n8n, the metadata address. Here
                the address that was checked IS the address that is connected to.
                Redirects are not followed; a caller that wants them re-checks
                each hop (image_proxy.fetch_allowed_image).
secret_headers  our own webhooks. The ONE place that attaches the shared secret,
                and only for a host on the installation's list.

Pasted links that Baserow downloads (POST /api/upload-from-url) are safe in the
same way on its side: its user_files handler fetches through `advocate`.
"""
import contextlib
import os
import re
import socket
import threading
import time

import requests
from requests.adapters import HTTPAdapter
from urllib3.connection import HTTPConnection, HTTPSConnection
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool
from urllib3.exceptions import NewConnectionError
from urllib3.util.connection import create_connection

from . import ssrf_guard
from .integrations import SECRET_HEADERS
from .webhook_address import AddressRefused, read_address   # T2671

HEADER_SECONDS = 30     # T2704: the whole status line and headers of a typed address
DEFAULT_WEBHOOK_HOSTS = ""   # public default: no outbound webhook host until N8N_WEBHOOK_HOSTS names one
# T2458: who may call those hosts. `tenant` = every address, `tenant:prefix` = only
# /webhook/<prefix>... (and /webhook-test/<prefix>...). A tenant not named here calls nothing.
DEFAULT_WEBHOOK_TENANTS = ""   # public default: none; one company and the operator panel need no list
_PLAIN_PATH = re.compile(r"/(?:webhook|webhook-test)/([A-Za-z0-9_-][A-Za-z0-9_./-]*)")


class NotPublic(requests.exceptions.ConnectionError):
    """The host does not resolve to a public address (now, at connection time)."""


class _Refused(Exception):
    """Not an OSError on purpose: urllib3 would take it for a network fault and retry."""


def _cut(sock):
    try:
        socket.socket.shutdown(sock, socket.SHUT_RDWR)     # also for TLS: wakes a blocked recv
    except OSError:
        pass                                              # already closed


@contextlib.contextmanager
def _cut_after(sock, seconds):
    """T2704: a socket timeout is per read; this one is for all of them together."""
    if sock is None:
        yield
        return
    timer = threading.Timer(seconds, _cut, (sock,))
    timer.daemon = True
    timer.start()
    try:
        yield
    finally:
        timer.cancel()


class _Checked:
    """Resolve once, check every answer, connect to one of exactly those."""

    def getresponse(self):
        end = time.monotonic() + HEADER_SECONDS
        with _cut_after(self.sock, HEADER_SECONDS):
            answer = super().getresponse()
        if time.monotonic() >= end:
            answer.close()
            raise socket.timeout("the answer took too long")
        return answer

    def _new_conn(self):
        try:
            ips = ssrf_guard._resolve(self.host)
        except (OSError, UnicodeError) as exc:
            raise _Refused("Host could not be resolved") from exc
        if not ips or not all(ssrf_guard._ip_is_public(ip) for ip in ips):
            raise _Refused("URL resolves to a private or non-public address")
        last = None
        for ip in ips[:4]:
            try:
                return create_connection((ip, self.port), self.timeout, socket_options=self.socket_options)
            except OSError as exc:
                last = exc
        raise NewConnectionError(self, "Could not connect") from last


class _Http(_Checked, HTTPConnection):
    pass


class _Https(_Checked, HTTPSConnection):      # the certificate is still checked against the NAME
    pass


class _HttpPool(HTTPConnectionPool):
    ConnectionCls = _Http


class _HttpsPool(HTTPSConnectionPool):
    ConnectionCls = _Https


class _PublicOnly(HTTPAdapter):
    def init_poolmanager(self, *a, **kw):
        super().init_poolmanager(*a, **kw)
        self.poolmanager.pool_classes_by_scheme = {"http": _HttpPool, "https": _HttpsPool}


def public_get(url, **kw):
    """requests.get for an address a person typed. Give a timeout; with
    stream=True close the answer. Raises requests.RequestException."""
    reason = ssrf_guard.check_public_url(url)       # scheme, port, and a readable refusal
    if reason:
        raise NotPublic(reason)
    kw.setdefault("timeout", (5, 15))
    kw["allow_redirects"] = False
    s = requests.Session()
    s.trust_env = False                             # a proxy from the environment would resolve for us
    s.mount("http://", _PublicOnly())
    s.mount("https://", _PublicOnly())
    try:
        return s.get(url, **kw)
    except _Refused as exc:
        raise NotPublic(str(exc)) from exc


class TooBig(requests.exceptions.RequestException):
    """The answer is larger, slower or packed differently than the caller allows."""


def read_capped(resp, max_bytes, seconds=30):
    """The body of a stream=True answer, never more than max_bytes in memory (T2458).
    Ask with Accept-Encoding: identity -- a compressed answer is refused, because a
    few KB of it can unpack to gigabytes."""
    enc = str(resp.headers.get("Content-Encoding") or "").strip().lower()
    if enc not in ("", "identity"):
        raise TooBig("compressed answer refused")
    declared = str(resp.headers.get("Content-Length") or "")
    if declared.isdigit() and int(declared) > max_bytes:
        raise TooBig("%s bytes > %d" % (declared, max_bytes))
    end, body = time.monotonic() + seconds, bytearray()
    late = "slower than %d s" % seconds
    # T2704: a block of 64 KB can take any time to fill, so the clock also cuts the socket
    fp = getattr(getattr(getattr(resp, "raw", None), "_fp", None), "fp", None)
    try:
        with _cut_after(getattr(getattr(fp, "raw", None), "_sock", None), seconds):
            for chunk in resp.iter_content(65536):
                body += chunk
                if len(body) > max_bytes:
                    raise TooBig("more than %d bytes" % max_bytes)
                if time.monotonic() > end:
                    raise TooBig(late)
    except TooBig:
        raise
    except (requests.RequestException, OSError) as exc:
        if time.monotonic() >= end:
            raise TooBig(late) from exc
        raise
    if time.monotonic() >= end:
        raise TooBig(late)
    return bytes(body)


def webhook_hosts():
    """Hosts our own webhooks may live on: N8N_WEBHOOK_HOSTS, comma-separated."""
    raw = os.getenv("N8N_WEBHOOK_HOSTS", DEFAULT_WEBHOOK_HOSTS) or ""
    return {h.strip().lower() for h in raw.split(",") if h.strip()}


def tenant_may_call(tenant_id, url):
    """T2458 (R2-17): may a button of THIS workspace call this address on our webhook
    hosts? They are shared by everybody on the installation and the secret makes the
    call trusted, so one workspace's designer must not reach another's workflow.
    N8N_WEBHOOK_TENANTS overrides the default above. One company = always yes."""
    from .edablo_mode import is_self_hosted, is_single
    tid = str(tenant_id or "").strip().lower()
    try:
        path = read_address(url).path
    except AddressRefused:
        return False
    if is_single():
        return True
    if not tid:
        return False
    raw = os.getenv("N8N_WEBHOOK_TENANTS") or ""
    if not raw.strip():
        if is_self_hosted():                  # many companies: only the operator's own panel
            from .tenant_manager import is_management_tenant
            return bool(is_management_tenant(tid))
        raw = DEFAULT_WEBHOOK_TENANTS
    for entry in raw.split(","):
        name, limited, prefix = entry.strip().partition(":")
        if name.strip().lower() != tid:
            continue
        if not limited:
            return True
        # No % , .. or // : the address must be read by n8n the way it is read here.
        m = _PLAIN_PATH.fullmatch(path)
        prefix = prefix.strip()
        if prefix and m and ".." not in path and "//" not in path and m.group(1).startswith(prefix):
            return True
    return False


def secret_headers(url, secret=None, base=None, own_url=False, tenant=None):
    """`base` plus the shared secret when one is set. `own_url`: the address comes
    from the operator's .env, not from a page or a person; otherwise `tenant` says
    whose button it is (tenant_may_call). Send to read_address(url).url, the address that
    was checked here. The caller must not follow redirects: requests carries the header to the next host."""
    headers = dict(base or {})
    secret = secret or os.getenv("N8N_WEBHOOK_SECRET") or ""
    try:
        host = read_address(url, operator=own_url).host
    except AddressRefused:
        return headers
    if secret and (own_url or (host in webhook_hosts() and tenant_may_call(tenant, url))):
        headers.update(dict.fromkeys(SECRET_HEADERS, secret))
    return headers


def stored_files():
    """get(name): a streamed answer with one attachment from OUR Baserow, over the
    internal address, on one kept-open connection (T2436: thousands of files in a row).
    The address is ours and the name is a path segment, so public_get does not apply."""
    from urllib.parse import quote

    from .baserow_net import _br_internal_url, br_host_headers
    s = requests.Session()
    s.trust_env = False
    base = _br_internal_url().rstrip("/") + "/media/user_files/"
    headers = br_host_headers(**{"Accept-Encoding": "identity"})

    def get(name):
        return s.get(base + quote(name, safe="._-~"), headers=headers, stream=True,
                     timeout=(5, 60), allow_redirects=False)
    return get


def store_file(name, f):
    """Put one file into OUR Baserow, read in slices (T2436). -> the answer."""
    import io

    from .baserow_client import BASEROW_TOKEN
    from .baserow_net import _br_internal_url, br_host_headers
    from .router_files import _MultipartStream, _stored_mime
    size = f.seek(0, io.SEEK_END)
    f.seek(0)
    body = _MultipartStream(f, size, name, _stored_mime(f.read(16), ""))
    s = requests.Session()
    s.trust_env = False
    return s.post(_br_internal_url().rstrip("/") + "/api/user-files/upload-file/", data=body, timeout=(10, 300),
                  headers=br_host_headers(Authorization=f"Token {BASEROW_TOKEN}", **{"Content-Type": body.content_type}))
