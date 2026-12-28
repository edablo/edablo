#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_t2677_mail_parts.py -- T2677: how the mail step puts a body in parts together.
#   python3 backend/scripts/test_t2677_mail_parts.py
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from fastapi import HTTPException  # noqa: E402

from backend import public_demo, router_automation_email as m  # noqa: E402

FAILS = []


def check(name, cond, extra=None):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else "  -> %r" % (extra,)))
    if not cond:
        FAILS.append(name)


SENT = []
m._verify_automation_key = lambda request, scope: {"tenant_id": "t", "id": 1, "created_by": "u"}
m.ip_key = lambda request: "ip"
m.log_change = lambda *a, **k: None
m.mailer.deliver = lambda to, subject, html="", text="": (SENT.append((html, text)), (m.mailer.DELIVERED, ""))[1]
public_demo.mail_blocked = lambda t: False


class Request:
    headers = {}


def send(**body):
    SENT.clear()
    try:
        m.automation_email(Request(), dict({"to": "a@example.com", "subject": "S"}, **body))
        return SENT[0]
    except HTTPException as e:
        return e.status_code


VALUE = 'Tom & "Co" <b>x</b>'
r = send(html=True, parts=[{"html": "<p>"}, {"text": VALUE}, {"html": "</p>"}])
check("the author's HTML stays, a value is shown as it stands",
      r == ("<p>Tom &amp; &quot;Co&quot; &lt;b&gt;x&lt;/b&gt;</p>", ""), r)
r = send(parts=[{"html": '<a href="https://example.com/?a='}, {"text": "1&b='2"}, {"html": '">x</a>'}])
check("a value inside a link stays one value", r == ('<a href="https://example.com/?a=1&amp;b=&#x27;2">x</a>', ""), r)
r = send(parts=[{"rich": '<p onclick="x()">Hi <b>you</b> <a href="https://example.com">l</a></p><script>1</script>'}])
check("a value inserted as HTML keeps formatting and links only", isinstance(r, tuple) and "<b>you</b>" in r[0]
      and 'href="https://example.com"' in r[0] and "onclick" not in r[0] and "script" not in r[0], r)
r = send(parts=[{"text": "a\nb"}, {"text": 5}, {"text": None}])
check("line breaks and numbers pass, an empty value adds nothing", r == ("a\nb5", ""), r)
check("plain text is sent as before", send(body=VALUE, html=False) == ("", VALUE))
check("a step saved earlier is sent as before", send(body="<p>x</p>", html=True) == ("<p>x</p>", ""))
check("nothing but empty values is an empty body", send(parts=[{"text": ""}]) == 422)
for name, parts in (("not a list", "x"), ("an unknown kind", [{"raw": "x"}]), ("two kinds in one part", [{"html": "a", "text": "b"}]),
                    ("not an object", ["x"]), ("too many", [{"text": "x"}] * (m.MAX_PARTS + 1) if hasattr(m, "MAX_PARTS") else 1),
                    ("too long", [{"text": "x" * m.MAX_BODY}, {"text": "x"}])):
    check("refused: " + name, send(parts=parts) == 422)

print("%d FAILED" % len(FAILS) if FAILS else "all passed")
sys.exit(1 if FAILS else 0)
