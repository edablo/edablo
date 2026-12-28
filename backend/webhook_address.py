# SPDX-License-Identifier: AGPL-3.0-or-later
"""The one reader of a webhook address (T2671).

read_address(text) -> Address(host, path, url), or AddressRefused with a sentence for
the person. Everything that decides about an address (host list, workspace list, the
secret) and everything that sends to it uses the SAME result, and `url` is put together
from the checked parts. What the reader guarantees:

  * https, a plain host name, the standard port, no user name or password;
  * only visible characters, no backslash, no "." or ".." step in the path;
  * the HTTP library connects to the same host (asked, not assumed).

`operator=True`: an address from the installation's own .env (the mail webhook). It may
be http, may carry a port (often it is a container next door) and a login (basic auth).
"""
import re
from collections import namedtuple
from urllib.parse import unquote, urlsplit

from requests.exceptions import RequestException
from requests.models import PreparedRequest
from urllib3.exceptions import HTTPError
from urllib3.util import parse_url

Address = namedtuple("Address", "host path url")

_HOST = re.compile(r"[a-z0-9_](?:[a-z0-9_-]*[a-z0-9_])?(?:\.[a-z0-9_](?:[a-z0-9_-]*[a-z0-9_])?)*")


_LOGIN = re.compile(r"[A-Za-z0-9._~%!$&'()*+,;=:-]*")


class AddressRefused(ValueError):
    """str() is the user-facing reason; it starts with a verb: "The address " + reason."""


def text_refusal(text):
    """None, or why this text cannot be an address: shared by every guard of an address."""
    if "\\" in text:
        return "may not contain a backslash."
    if any(ch.isspace() or not ch.isprintable() for ch in text):
        return "may not contain spaces or invisible characters. Write a space as %20."
    return None


def plain_host(host):
    """Is this (lower-case, ASCII) text a plain host name?"""
    return len(host) <= 253 and bool(_HOST.fullmatch(host))


def _library_host(url):
    """The host requests/urllib3 would connect to."""
    p = PreparedRequest()
    p.prepare_url(url, None)
    return (parse_url(p.url).host or "").lower()


def read_address(text, operator=False):
    if not isinstance(text, str) or not text.strip():
        raise AddressRefused("is empty.")
    text = text.strip()
    why = text_refusal(text)
    if why:
        raise AddressRefused(why)
    try:
        p = urlsplit(text)
        port = p.port
    except ValueError:
        raise AddressRefused("is not a valid address.") from None
    scheme = p.scheme.lower()
    if scheme != "https" and not (operator and scheme == "http"):
        raise AddressRefused("must be https: it must start with https://.")
    login, at, _rest = p.netloc.rpartition("@")
    if at and not (operator and _LOGIN.fullmatch(login)):
        raise AddressRefused("may not contain a user name or password.")
    if port not in (None, 443) and not operator:
        raise AddressRefused("must use the standard https port (443).")
    host = (p.hostname or "").lower()
    if not plain_host(host):
        raise AddressRefused("has no valid host name.")
    path = p.path or "/"
    if any(unquote(step) in (".", "..") for step in path.split("/")):
        raise AddressRefused('may not contain "." or ".." as a step of the path.')
    keep_port = operator and port is not None
    url = "%s://%s%s%s%s%s" % (scheme, login + at, host, ":%d" % port if keep_port else "", path,
                             "?" + p.query if p.query else "")
    try:
        same = _library_host(url) == host
    except (RequestException, HTTPError, ValueError):
        same = False
    if not same:
        raise AddressRefused("is not a valid address.")
    return Address(host, path, url)
