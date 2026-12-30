# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/pdf_gotenberg.py
# T45 S0 -- the render->PDF transport. One job: hand a finished print-HTML
# document to Chromium and get PDF bytes back.
#
# WHY GOTENBERG (and not ReportLab, which router_export.py already uses):
#   router_export._write_pdf renders a TABLE -- one flat matrix, and platypus does
#   that well. T45 renders a PAGE: a stack of sections, each a 24-column grid of
#   heterogeneous widgets (stat tiles, charts, rich text, images, tables). That is
#   a LAYOUT problem, and the only layout engine we already own that speaks
#   grid/flex/rich-text/page-break-inside is Chromium. Reimplementing it as
#   platypus frame arithmetic would mean maintaining a second layout engine.
#   The DATA layer is NOT duplicated: pdf_render reuses router_export._build_export
#   verbatim (role-gating, field resolution, grouping, subtotals, chips). Only the
#   final paint differs -- ReportLab for "dump these rows to a file" (T27),
#   Chromium for "print this page as laid out" (T45).
#
# WHY DIRECT (and not through the existing n8n Gotenberg flow, as DESIGN_pdf_export
# originally sketched): the container is published on 127.0.0.1:3200 on THIS host,
# so the backend reaches it with a plain HTTP call. Routing through n8n would add a
# hop, a second failure domain (n8n/SSH flakiness is a known operational fact --
# INSTRUKCJA) and a webhook secret, and would buy nothing: header/footer are just
# two more HTML parts, which we assemble ourselves anyway. The n8n PDF flows
# (rejestr czasu pracy) keep working untouched; they simply are not on this path.
#
# Verified on the live server (2026-07-14, Gotenberg 8.33.0): 200 OK; Polish
# diacritics render (the container embeds DejaVuSans + DejaVuSans-Bold from its own
# font set -- no @font-face base64 needed); header/footer .pageNumber/.totalPages/
# .date placeholders substitute correctly; printBackground paints chip fills.

import html
import logging
import os

import requests

from .pdf_limits import MAX_HTML_CHARS, PrintError

log = logging.getLogger('edablo.pdf_gotenberg')

# Container is published on the host loopback (docker ps: 127.0.0.1:3200->3000).
# Overridable so a rebuilt server / another deployment can repoint it without a code change.
GOTENBERG_URL = os.getenv("GOTENBERG_URL", "http://127.0.0.1:3200")
_ROUTE = "/forms/chromium/convert/html"
_TIMEOUT = 120          # a few-thousand-row table keeps Chromium busy for seconds
_HEALTH_TIMEOUT = 4
_CHARSET = '<head><meta charset="utf-8">'       # how every index_html of ours opens

# A4 in INCHES (Gotenberg's unit when the value carries no suffix).
A4_W, A4_H = 8.27, 11.7
# Margins leave room for the header/footer strips (top/bottom) + a side gutter.
_M_TOP, _M_BOTTOM, _M_SIDE = 0.7, 0.6, 0.47


class PdfServiceError(RuntimeError):
    """Gotenberg is unreachable or refused the document. Callers map this to 503/502."""


def is_available(base: str = "") -> bool:
    """Cheap liveness probe -- lets the endpoint answer with a clear 503 instead of
    a stack trace when the container is down."""
    try:
        r = requests.get((base or GOTENBERG_URL) + "/health", timeout=_HEALTH_TIMEOUT)
        return r.status_code == 200
    except Exception:
        return False


def post_form(base: str, route: str, files, data=None, timeout=_TIMEOUT):
    """The one place that sends a document to a Gotenberg container: this module's Chromium,
    and the LibreOffice of a self-hosted installation (office_convert.py, T2531)."""
    return requests.post(base + route, files=files, data=data, timeout=timeout)


def html_to_pdf(index_html: str, header_html: str = "", footer_html: str = "",
                landscape: bool = False, doc_title: str = "") -> bytes:
    """print-HTML -> PDF bytes.

    index_html MUST be fully self-contained: Chromium runs inside the Gotenberg
    container with no session cookie and no route back to the panel, so every
    asset has to be inlined (images as data: URIs, CSS in a <style>). pdf_render
    guarantees that.

    header/footer are SEPARATE Chromium documents: they inherit no styling from
    index.html (own <style> required) and are clipped to the top/bottom margins
    declared here -- hence the deliberately roomy _M_TOP/_M_BOTTOM.
    """
    if len(index_html) > MAX_HTML_CHARS:                    # T2493 (R2-67)
        raise PrintError('This document is too large to print. Narrow the filter or print one section')
    # T736: without a title of its own Chromium stamps the SOURCE FILE name into the PDF's
    # Title -- and Gotenberg names that upload with a UUID, so viewers showed
    # "412b1618-....html" above a file saved as Nowak_Anna_2026-07-31.pdf. Chrome
    # displays Title, not the file name, so the two must be set from one value.
    # T2724: from <title>, not the "metadata" form field: Gotenberg 9 refuses that field on
    # this route (400), and <title> gives the same Title on 8 and 9. After the charset, which
    # has to stay within the first 1024 bytes however long the title is.
    if doc_title:
        index_html = index_html.replace(
            _CHARSET, _CHARSET + "<title>" + html.escape(doc_title) + "</title>", 1)
    files = [("files", ("index.html", index_html.encode("utf-8"), "text/html"))]
    if header_html:
        files.append(("files", ("header.html", header_html.encode("utf-8"), "text/html")))
    if footer_html:
        files.append(("files", ("footer.html", footer_html.encode("utf-8"), "text/html")))

    data = {
        "paperWidth":      str(A4_W),
        "paperHeight":     str(A4_H),
        "marginTop":       str(_M_TOP),
        "marginBottom":    str(_M_BOTTOM),
        "marginLeft":      str(_M_SIDE),
        "marginRight":     str(_M_SIDE),
        "printBackground": "true",       # without this every chip / header fill prints white
        "landscape":       "true" if landscape else "false",
    }

    try:
        resp = post_form(GOTENBERG_URL, _ROUTE, files, data)
    except Exception as exc:                                    # container down / network
        log.warning('gotenberg unreachable: %s', exc)       # T2493 (R2-71): the address stays in the log
        raise PdfServiceError('The PDF service is not answering. Try again in a moment') from exc
    if resp.status_code != 200:
        log.warning('gotenberg %s: %s', resp.status_code, (resp.text or '')[:300].strip())
        raise PdfServiceError('The PDF service could not make this document')
    if not resp.content:
        raise PdfServiceError("PDF service returned an empty document")
    return resp.content
