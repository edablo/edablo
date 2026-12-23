# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/office_convert.py -- T2531: Office document -> PDF in a self-hosted installation.
#
# The service `office` of docker-compose.yml is the Gotenberg image with only its
# LibreOffice part switched on. It is asked over HTTP through `office-gate`, and has no way
# out of its network. Our own servers do not set OFFICE_CONVERT_URL: there
# router_thumbnail keeps calling unoconvert.
import os

import requests

from . import pdf_gotenberg

_ROUTE = "/forms/libreoffice/convert"


class OfficeUnavailable(RuntimeError):
    """The service does not answer."""


class OfficeRefused(RuntimeError):
    """The service answered, but made no PDF of this file."""


def url():
    return (os.environ.get("OFFICE_CONVERT_URL") or "").rstrip("/")


def is_available():
    return bool(url()) and pdf_gotenberg.is_available(url())


def to_pdf(data, ext, timeout):
    """`ext` (".docx") is how the service tells the format; the real name is not sent."""
    try:
        r = pdf_gotenberg.post_form(url(), _ROUTE, {"files": ("document" + ext, data)}, timeout=(5, timeout))
    except requests.Timeout as exc:
        raise TimeoutError("office conversion timed out") from exc
    except requests.RequestException as exc:
        raise OfficeUnavailable(type(exc).__name__) from exc
    if r.status_code in (502, 503, 504):
        # 503 is Gotenberg's own time limit or a full queue; 502 the gate without its service.
        raise OfficeUnavailable("HTTP %s" % r.status_code)
    if r.status_code != 200 or not r.content.startswith(b"%PDF"):
        raise OfficeRefused("HTTP %s: %s" % (r.status_code, r.text[:200] if r.status_code != 200 else "no PDF"))
    return r.content
