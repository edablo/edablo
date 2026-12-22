#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2411 p.5 -- comment bodies are sanitised on the server.
  python3 backend/scripts/test_comment_sanitize.py
"""
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
from backend.comments import sanitize_body as S, parse_mentions   # noqa: E402
PASS, FAIL = 0, []
def check(l, c, x=None):
    global PASS
    if c: PASS += 1
    else: FAIL.append(l + ('' if x is None else f' [{x}]'))

m = '<p>hi <span data-mention="a@example.org">@Ann</span> <strong>ok</strong></p>'
check('composer output passes unchanged', S(m) == m, S(m))
check('mention survives', parse_mentions(S(m)) == {'a@example.org'})
check('script dropped with its text', 'alert' not in S('a<script>alert(1)</script>b') and S('a<script>alert(1)</script>b') == 'ab', S('a<script>alert(1)</script>b'))
check('event handler removed', 'onerror' not in S('<span onclick="x()" data-mention="a@x">q</span>'), S('<span onclick="x()" data-mention="a@x">q</span>'))
check('img dropped', '<img' not in S('<img src=x onerror=alert(1)>t'), S('<img src=x onerror=alert(1)>t'))
check('javascript: link loses href', 'javascript' not in S('<a href="javascript:alert(1)">x</a>'), S('<a href="javascript:alert(1)">x</a>'))
check('https link kept with rel', 'href="https://e.com/a?b=1&amp;c=2"' in S('<a href="https://e.com/a?b=1&c=2">x</a>') and 'noopener' in S('<a href="https://e.com">x</a>'))
check('style attribute removed', 'style' not in S('<p style="x:y">t</p>'))
check('text is escaped', S('1 < 2 & 3') == '1 &lt; 2 &amp; 3', S('1 < 2 & 3'))
check('unclosed tags are closed', S('<p><strong>x') == '<p><strong>x</strong></p>', S('<p><strong>x'))
check('iframe dropped', 'iframe' not in S('<iframe src="//e"></iframe>z'))
check('mention attr only on span', 'data-mention' not in S('<a data-mention="v@x" href="https://e">t</a>'))
# T2448 p6: what people see is kept, what is dangerous is not
check('mention chip class kept', S('<span class="edablo-mention" data-mention="a@x">@A</span>') == '<span class="edablo-mention" data-mention="a@x">@A</span>', S('<span class="edablo-mention" data-mention="a@x">@A</span>'))
check('other class dropped', 'class' not in S('<span class="evil" data-mention="a@x">q</span>'))
check('class on a non-span dropped', 'class' not in S('<p class="edablo-mention">q</p>'))
check('alignment kept, rebuilt', S('<div style="text-align: center; background:url(http://x)">t</div>') == '<div style="text-align: center;">t</div>', S('<div style="text-align: center; background:url(http://x)">t</div>'))
check('other style still dropped', 'style' not in S('<p style="color:red">t</p>'))
check('alignment value outside the list dropped', 'style' not in S('<p style="text-align: expression(alert(1))">t</p>'))
check('www link gets https', 'href="https://www.firma.pl"' in S('<a href="www.firma.pl">x</a>'), S('<a href="www.firma.pl">x</a>'))
check('host/path link gets https', 'href="https://firma.pl/x?y=1"' in S('<a href="firma.pl/x?y=1">x</a>'))
check('mailto kept', 'href="mailto:a@example.org"' in S('<a href="mailto:a@example.org">x</a>'))
check('javascript with tab refused', 'href' not in S('<a href="java\tscript:alert(1)">x</a>'), S('<a href="java\tscript:alert(1)">x</a>'))
check('entity-spelled javascript refused', 'href' not in S('<a href="javascript&colon;alert(1)">x</a>'), S('<a href="javascript&colon;alert(1)">x</a>'))
check('data: refused', 'href' not in S('<a href="data:text/html,x">x</a>'))
check('x.y:alert refused', 'href' not in S('<a href="x.y:alert(1)">x</a>'))
check('protocol-relative refused', 'href' not in S('<a href="//evil.com">x</a>'))
print(f"{PASS} passed, {len(FAIL)} failed")
for f in FAIL: print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
