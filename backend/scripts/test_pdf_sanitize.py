#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_pdf_sanitize.py -- T2431: rich text printed into a PDF cannot
carry script, event handlers, or anything that makes Gotenberg's Chromium fetch a URL;
the formatting people actually use survives.

The regex sanitiser before it stripped `on*="..."` only in DOUBLE quotes and let every
attribute through on div/span/p/a. Chromium in the Gotenberg container has network, so
`<div onfocus='...' autofocus>` or `style="background:url(http://169.254.169.254/)"`
ran / fetched while the document printed. And a Text widget's `content` composed record
values ({{field_12}}) into that HTML unescaped -- a value typed into an ordinary field.
    python3 backend/scripts/test_pdf_sanitize.py
"""
import os, sys
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend.pdf_sanitize import sanitize_rich_html as S
    from backend.pdf_common import _render_text
    from backend import ssrf_guard
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_pdf_sanitize", e)

passed = failed = 0
def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))

# ── the audit's payloads, exactly ─────────────────────────────────────────────
ATTACKS = {
    "single-quoted handler + autofocus": "<div onfocus='fetch(\"http://baserow/api/\")' autofocus tabindex=1>x</div>",
    "unquoted handler": "<img src=x onerror=alert(1)>",
    "double-quoted handler": '<p onclick="alert(1)">x</p>',
    "handler with odd spacing": '<span   ONMOUSEOVER =  "alert(1)">x</span>',
    "style url() to metadata": '<div style="background:url(http://169.254.169.254/latest/meta-data/)">x</div>',
    "style background-image": "<span style='background-image:url(http://127.0.0.1:3200/)'>x</span>",
    "style @import / expression": '<p style="color:red;@import url(http://x);width:expression(alert(1))">x</p>',
    "css escape in style": '<p style="background:u\\72l(http://x)">x</p>',
    "image-set": '<p style="background:image-set(\'http://x\' 1x)">x</p>',
    "script element": "<script>fetch('http://baserow')</script>ok",
    "style element": "<style>body{background:url(http://x)}</style>ok",
    "iframe": "<iframe src='http://127.0.0.1:8083/'></iframe>ok",
    "object/embed": "<object data='http://x'></object><embed src='http://x'>ok",
    "svg onload": "<svg onload=alert(1)><image href='http://x'/></svg>ok",
    "link/meta/base": "<link rel=stylesheet href=http://x><meta http-equiv=refresh content='0;url=http://x'><base href=http://x>ok",
    "img external src": "<img src='http://169.254.169.254/x.png'>",
    "img protocol-relative": "<img src='//evil/x.png'>",
    "javascript: link": "<a href='javascript:alert(1)'>x</a>",
    "entity-encoded javascript: link": "<a href='java&#115;cript&#58;alert(1)'>x</a>",
    "tab inside scheme": "<a href='java\tscript:alert(1)'>x</a>",
    "data: html link": "<a href='data:text/html,<script>alert(1)</script>'>x</a>",
    "unclosed tag tricks": "<div<script>alert(1)</script>",
    "comment smuggling": "<!--><script>alert(1)</script>-->ok",
    "nested script split": "<scr<script>ipt>alert(1)</script>",
    "form/input autofocus": "<input autofocus onfocus=alert(1)><form action=http://x><button>b</button></form>",
    "srcset": "<img src='data:image/png;base64,AAAA' srcset='http://x 2x'>",
}
BAD = ('onerror', 'onfocus', 'onclick', 'onmouseover', 'onload', 'autofocus',
       'url(', 'http://', '//evil', 'javascript', '<script', '<style', '<iframe',
       '<object', '<embed', '<svg', '<link', '<meta', '<base', '<input', '<form',
       'expression', '@import', 'srcset', 'image-set', 'data:text')
for name, payload in ATTACKS.items():
    out = S(payload)
    low = out.lower()
    hit = [b for b in BAD if b in low]
    # A word like `alert(1)` may survive as TEXT (escaped, inert) -- that is fine; it
    # must not survive as markup. What must never appear is any of BAD.
    ok("attack neutralised: " + name, not hit, (hit, out))

# ── the formatting people use survives, byte for byte where it can ────────────
KEEP = [
    ('<p><b>Bold</b> and <strong>strong</strong>, <i>it</i>, <em>em</em>, <u>u</u>, <s>s</s></p>', None),
    ('<ul><li>one</li><li>two</li></ul><ol><li>a</li></ol>', None),
    ('<h1>T</h1><h2>T</h2><h3>T</h3><h4>T</h4>', None),
    ('<p style="color:#c00000;text-align:center">red</p>', '<p style="color:#c00000;text-align:center">red</p>'),
    ('<span style="color: rgb(12, 34, 56); background-color: #ffff00">hi</span>',
     '<span style="color:rgb(12, 34, 56);background-color:#ffff00">hi</span>'),
    ('<a href="https://edablo.pl/x?a=1&amp;b=2">link</a>', None),
    ('<a href="mailto:biuro@example.com">mail</a>', None),
    ('<table><thead><tr><th>A</th></tr></thead><tbody><tr><td colspan="2">1</td></tr></tbody></table>', None),
    ('<p>line<br/>break</p><hr/>', None),
    ('<img src="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABAQAAAAA3bvkkAAAACklEQVR4nGNgAAAAAgABSK+kcQAAAABJRU5ErkJggg==" alt="logo" width="120"/>', None),
    ('Plain text &amp; ampersand &lt;tag&gt;', None),
]
for html, expect in KEEP:
    out = S(html)
    ok("formatting kept: " + html[:50], out == (expect or html), out)

ok("unknown tag unwrapped, its text kept", S('<font color=red>Hi</font>') == 'Hi', S('<font color=red>Hi</font>'))
ok("unbalanced markup is closed", S('<b><i>x</b>') == '<b><i>x</i></b>', S('<b><i>x</b>'))
ok("stray < is escaped text", S('a < b') == 'a &lt; b', S('a < b'))
ok("empty / None", S('') == '' and S(None) == '')

# ── the text widget end to end ────────────────────────────────────────────────
w = {'type': 'text', 'config': {'content': "<p onfocus='x' style='background:url(http://169.254.169.254/)'>Hi <b>you</b></p>"}}
out = _render_text(w)
ok("_render_text goes through the sanitiser", 'onfocus' not in out and 'url(' not in out and '<b>you</b>' in out, out)

# ── record values composed into `content` are TEXT, not markup ────────────────
from backend.compose_text import resolve_tokens, make_lookup
from backend.pdf_common import _esc
rec = {'Note': "<img src=x onerror=alert(1)><div style='background:url(http://169.254.169.254/)'>"}
lookup = make_lookup(rec, {'field_12': 'Note'})
composed = resolve_tokens('<p>{{field_12}}</p>', lookup, escape=_esc)
printed = _render_text({'type': 'text', 'config': {'content': composed}})
ok("a field value composed into content prints as text",
   '&lt;img' in printed and '<img' not in printed and '<div style' not in printed,   # url( may remain as inert TEXT
   printed)
# The real composition path: pdf_record._compose_text_widget must pass the escape.
import inspect
from backend import pdf_record
src = inspect.getsource(pdf_record._compose_text_widget)
ok("pdf_record._compose_text_widget escapes the content slot", "'content': _esc" in src)

# ── the guard the image path relies on refuses the audit's addresses ─────────
for u in ('http://169.254.169.254/latest/meta-data/', 'http://127.0.0.1:8083/', 'file:///etc/passwd'):
    ok("ssrf_guard refuses " + u, bool(ssrf_guard.check_public_url(u)))

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
