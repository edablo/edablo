# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/pdf_sanitize.py  (T2431)
# Allow-list sanitiser for rich text that goes into a PDF document.
#
# Why an own parser and not nh3/bleach: neither is installed, and on this host a
# new package is a `pip install --user` into the ONE site-packages that LIVE runs
# from (KL-569, KL-567). The stdlib HTMLParser tokenises the way a browser does
# for the cases that matter here (quotes of any kind, unquoted values, stray
# `<`), and the output is REBUILT from the tokens -- nothing of the input passes
# through as a string, so a construct the parser did not understand cannot reach
# Chromium either: it is dropped or escaped.
#
# The regex it replaces stripped `on*="..."` only in double quotes and let every
# attribute through on div/span/p/a, so `onfocus='...' autofocus` and
# `style="background:url(http://169.254.169.254/)"` reached Gotenberg's Chromium,
# which has network.
import re
from html import escape as _escape
from html.parser import HTMLParser

# Tags kept (attributes are filtered separately). Everything else is unwrapped:
# the tag goes, its text stays.
_KEEP = frozenset((
    'b', 'i', 'u', 's', 'em', 'strong', 'br', 'p', 'ul', 'ol', 'li',
    'h1', 'h2', 'h3', 'h4', 'span', 'div', 'a', 'blockquote', 'hr', 'sub', 'sup',
    'table', 'thead', 'tbody', 'tr', 'td', 'th', 'img',
))
_VOID = frozenset(('br', 'hr', 'img'))
# Tags whose CONTENT is dropped together with the tag -- their text is code or
# markup, never prose a reader should see.
_DROP_CONTENT = frozenset((
    'script', 'style', 'iframe', 'object', 'embed', 'template', 'svg', 'math',
    'noscript', 'textarea', 'select', 'title', 'head', 'frameset', 'frame',
    'noembed', 'xmp', 'plaintext', 'applet', 'canvas', 'video', 'audio',
))

# Inline CSS kept: text appearance and simple box properties. No property that
# takes a URL, positions anything, or loads anything.
_CSS_PROPS = frozenset((
    'color', 'background-color', 'font-weight', 'font-style', 'font-size',
    'text-decoration', 'text-align', 'vertical-align', 'line-height',
    'margin', 'margin-top', 'margin-bottom', 'margin-left', 'margin-right',
    'padding', 'padding-top', 'padding-bottom', 'padding-left', 'padding-right',
    'border', 'border-top', 'border-bottom', 'border-left', 'border-right',
    'border-color', 'border-width', 'border-style', 'border-collapse',
    'width', 'height', 'white-space', 'list-style-type',
))
# A value is letters, digits, #, %, ., commas, spaces, minus and rgb()/hsl()
# colour functions -- nothing else. `url(`, `image-set(`, `expression(`, `\`
# escapes and `@import` all fail this.
_CSS_VALUE = re.compile(r'^(?:[A-Za-z0-9#%.,\s-]|(?:rgba?|hsla?)\([0-9.,%\s]*\))*$')

_HREF_OK = re.compile(r'^(?:https?:|mailto:)', re.I)
_IMG_SRC_OK = re.compile(r'^data:image/(?:png|jpe?g|gif|webp);base64,[A-Za-z0-9+/=\s]+$', re.I)
_NUM = re.compile(r'^\d{1,4}$')


def _clean_style(value):
    out = []
    for decl in str(value or '').split(';'):
        if ':' not in decl:
            continue
        prop, val = decl.split(':', 1)
        prop, val = prop.strip().lower(), val.strip()
        if prop in _CSS_PROPS and val and len(val) <= 100 and _CSS_VALUE.match(val):
            out.append('%s:%s' % (prop, val))
    return ';'.join(out)


def _clean_attrs(tag, attrs):
    out = []
    for name, value in attrs:
        name = (name or '').lower()
        value = '' if value is None else value
        if name == 'style':
            v = _clean_style(value)
            if v:
                out.append(('style', v))
        elif tag == 'a' and name == 'href':
            v = value.strip()
            if _HREF_OK.match(v):
                out.append(('href', v))
        elif tag == 'img' and name == 'src':
            # Only an inline picture: Chromium must not fetch anything while it prints.
            if _IMG_SRC_OK.match(value.strip()):
                out.append(('src', value.strip()))
        elif tag == 'img' and name in ('width', 'height'):
            if _NUM.match(value.strip()):
                out.append((name, value.strip()))
        elif tag == 'img' and name == 'alt':
            out.append(('alt', value))
        elif tag in ('td', 'th') and name in ('colspan', 'rowspan'):
            if _NUM.match(value.strip()):
                out.append((name, value.strip()))
        elif name == 'align' and value.strip().lower() in ('left', 'center', 'right', 'justify'):
            out.append(('align', value.strip().lower()))
    return out


class _Sanitiser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.open = []          # kept tags currently open, for balanced closing
        self.drop = 0           # depth inside a _DROP_CONTENT element

    def _start(self, tag, attrs, self_closing):
        tag = tag.lower()
        if tag in _DROP_CONTENT:
            if not self_closing:
                self.drop += 1
            return
        if self.drop or tag not in _KEEP:
            return
        clean = _clean_attrs(tag, attrs)
        if tag == 'img' and not any(n == 'src' for n, _ in clean):
            return                                  # a picture we may not load is no picture
        a = ''.join(' %s="%s"' % (n, _escape(v, quote=True)) for n, v in clean)
        if tag in _VOID:
            self.out.append('<%s%s/>' % (tag, a))
        else:
            self.out.append('<%s%s>' % (tag, a))
            self.open.append(tag)

    def handle_starttag(self, tag, attrs):
        self._start(tag, attrs, False)

    def handle_startendtag(self, tag, attrs):
        self._start(tag, attrs, True)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in _DROP_CONTENT:
            self.drop = max(0, self.drop - 1)
            return
        if self.drop or tag not in _KEEP or tag in _VOID or tag not in self.open:
            return
        while self.open:
            t = self.open.pop()
            self.out.append('</%s>' % t)
            if t == tag:
                break

    def handle_data(self, data):
        if not self.drop:
            self.out.append(_escape(data, quote=False))

    # Comments, doctypes, processing instructions and CDATA are dropped.
    def handle_comment(self, data):
        pass

    def handle_decl(self, decl):
        pass

    def handle_pi(self, data):
        pass

    def unknown_decl(self, data):
        pass

    def result(self):
        self.close()
        while self.open:
            self.out.append('</%s>' % self.open.pop())
        return ''.join(self.out)


def sanitize_rich_html(html_str) -> str:
    """Designer- or record-supplied rich text -> HTML safe to print: allow-listed
    tags, no event handlers, inline CSS limited to plain values, links http(s) /
    mailto only, images only as data: URIs. Text is re-escaped."""
    p = _Sanitiser()
    p.feed(str(html_str or ''))
    return p.result()
