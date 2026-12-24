# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/comments.py
# T36 -- record comments store -> panel.comments (postgres_baserow).
#
# Baserow native row comments are OFF THE TABLE here: (a) they are a premium
# feature and this instance runs plain Open Source (0 licenses), and (b) even
# licensed they would be useless -- every write goes through one service
# BASEROW_TOKEN, so authorship would collapse onto a single service user.
# Comments are therefore OUR layer, authored by panel_users logins, stored in
# the `panel` schema next to audit_log / notifications (tenant_id in the row,
# nightly dump covers it, zero pollution of tenant Baserow bases).
#
# A comment addresses a record polymorphically by (table_id, row_id) -- the
# same way RecordHostStack addresses records -- no FK into arbitrary tenant
# tables.
#
# Mentions: the composer inserts <span data-mention="login">@Name</span> into
# the body HTML. parse_mentions() extracts the logins server-side on save; the
# producer in router_comments then calls notifications.notify(kind='mention')
# per login. Rendering always goes through the client's mdToHtml/DOMPurify
# sanitizer, so storing raw HTML here is the same contract as rich-text record
# fields.

import html as _html
import re

from .pg import pg_connect

_ENSURED = False

# Multi-statement DDL (single simple query, no params). Mirrors the
# snapshot_manager / notifications ensure pattern (CREATE SCHEMA/TABLE IF NOT
# EXISTS) so the store self-heals in both DEV and LIVE without an out-of-band
# migration.
_DDL = """
CREATE SCHEMA IF NOT EXISTS panel;
CREATE TABLE IF NOT EXISTS panel.comments (
    id                bigserial PRIMARY KEY,
    tenant_id         text,
    table_id          integer     NOT NULL,
    row_id            integer     NOT NULL,
    author            text        NOT NULL,          -- panel login (= email); never a Baserow user id
    body              text        NOT NULL,          -- rich text HTML; sanitized client-side on render
    parent_comment_id bigint,                        -- future threads; render is FLAT for now
    created_at        timestamptz NOT NULL DEFAULT now(),
    edited_at         timestamptz,
    resolved          boolean     NOT NULL DEFAULT false
);
CREATE INDEX IF NOT EXISTS comments_record_idx
    ON panel.comments (tenant_id, table_id, row_id, created_at);
"""


def ensure_comments_table():
    """Idempotent schema/table create (mirrors notifications.ensure_notifications_table).
    Cheap to call on every request -- guarded by a module flag after the first
    success. Fail-open: never raises."""
    global _ENSURED
    if _ENSURED:
        return
    try:
        conn = pg_connect(connect_timeout=3)
        try:
            with conn, conn.cursor() as cur:
                cur.execute(_DDL)
            _ENSURED = True
        finally:
            conn.close()
    except Exception as e:
        print(f"[COMMENTS] ensure failed: {e}")


# The composer stamps mentions as data-mention="<login>" on a span. Logins are
# emails; keep the character class permissive but quote-bounded.
# T2578: only inside a tag. The same characters typed as TEXT (stored as &lt;span
# data-mention="..."&gt;) mention nobody and must not notify anybody.
_MENTION_RE = re.compile(r'<[^<>]*\sdata-mention="([^"]+)"')

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def parse_mentions(body):
    """Set of mentioned logins (lowercased) found in a comment body HTML."""
    if not body:
        return set()
    return {m.strip().lower() for m in _MENTION_RE.findall(str(body)) if m.strip()}


def plain_excerpt(body, limit=160):
    """Plain-text excerpt of a comment body for the notification body / mail:
    tags stripped, entities unescaped, whitespace collapsed, clipped."""
    if not body:
        return ""
    txt = _TAG_RE.sub(" ", str(body))
    txt = _html.unescape(txt)
    txt = _WS_RE.sub(" ", txt).strip()
    return txt[:limit] + ("\u2026" if len(txt) > limit else "")


def plain_text(body):
    """The whole text of a comment as people read it, line breaks kept (T2578)."""
    txt = re.sub(r"(?i)<br\s*/?>|</(p|div|li|h[1-6]|blockquote|pre)>", "\n", str(body or ""))
    txt = _html.unescape(_TAG_RE.sub("", txt)).replace("\u00a0", " ")
    return re.sub(r"\n{3,}", "\n\n", txt).strip()


# T2411 p.5: the body is HTML written by a browser and stored as is. The client
# renders it through DOMPurify, but a body is also read by mail, exports and any
# renderer written later -- so the server keeps ONLY what the composer makes:
# the tags below, href on links (http/https/mailto), the mention marker.
# Everything else (script, style, event handlers, javascript: links, comments,
# CDATA) is dropped; the text inside a dropped tag stays, escaped.
_OK_TAGS = {"p", "br", "ul", "ol", "li", "strong", "b", "em", "i", "u", "s", "del",
            "a", "code", "pre", "blockquote", "span", "div", "h1", "h2", "h3", "h4",
            "h5", "h6", "hr"}
_DROP_WITH_TEXT = {"script", "style", "iframe", "object", "embed", "template", "noscript", "svg", "math"}
_VOID = {"br", "hr"}
# T2448 p6: what people SEE must survive the server (the composer's own output): the
# mention chip class, text alignment (execCommand justify* writes a text-align style), and a
# link typed without a scheme (www.firma.pl). Nothing else of class/style is kept; the
# alignment is rebuilt from a closed list, never copied.
_ALIGN_TAGS = {"p", "div", "li", "blockquote", "h1", "h2", "h3", "h4", "h5", "h6"}
_ALIGN_RE = re.compile(r"(?:^|;)\s*text-align\s*:\s*(left|right|center|justify)\s*(?:;|$)", re.I)
_BARE_HOST = re.compile(r"^(?:[A-Za-z0-9\u00a1-\uffff-]+\.)+[A-Za-z\u00a1-\uffff]{2,}(?::\d{1,5})?(?:[/?#]\S*)?$")


def _href_ok(v):
    """The href to keep, or None. http(s), mailto, site paths and fragments pass as typed; an
    address without a scheme (www.firma.pl, firma.pl/x) becomes https://...; any other
    scheme (javascript:, data:, vbscript:, file:) is dropped."""
    v = (v or "").strip()
    if re.match(r"^(https?://|mailto:|/(?![/\\])|#)", v, re.I):
        return v
    if _BARE_HOST.match(v):
        return "https://" + v
    return None


def sanitize_body(body):
    from html.parser import HTMLParser
    out, skip = [], [0]

    class _P(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.open = []

        def handle_starttag(self, tag, attrs):
            if tag in _DROP_WITH_TEXT:
                skip[0] += 1
                return
            if skip[0] or tag not in _OK_TAGS:
                return
            keep = []
            for k, v in attrs:
                v = v or ""
                if tag == "a" and k == "href" and _href_ok(v) is not None:
                    keep.append(("href", _href_ok(v)))
                elif tag == "span" and k == "data-mention":
                    keep.append(("data-mention", v))
                elif tag == "span" and k == "class" and v.strip() == "edablo-mention":
                    keep.append(("class", "edablo-mention"))
                elif tag in _ALIGN_TAGS and k == "style" and _ALIGN_RE.search(v):
                    keep.append(("style", "text-align: %s;" % _ALIGN_RE.search(v).group(1).lower()))
            if tag == "a":
                keep += [("target", "_blank"), ("rel", "noopener noreferrer")]
            out.append("<" + tag + "".join(f' {k}="{_html.escape(v, quote=True)}"' for k, v in keep) + ">")
            if tag not in _VOID:
                self.open.append(tag)

        def handle_endtag(self, tag):
            if tag in _DROP_WITH_TEXT:
                skip[0] = max(0, skip[0] - 1)
                return
            if skip[0] or tag not in _OK_TAGS or tag in _VOID or tag not in self.open:
                return
            while self.open:
                t = self.open.pop()
                out.append(f"</{t}>")
                if t == tag:
                    break

        def handle_data(self, data):
            if not skip[0]:
                out.append(_html.escape(data, quote=False))

    p = _P()
    p.feed(str(body or ""))
    p.close()
    while p.open:
        out.append(f"</{p.open.pop()}>")
    return "".join(out)
