#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2740: a record-update link sends no locked field unless "Show on public form" is on, the
mail of an automation ends with the company's name, and one value gives at most one address.

Real here: get_public_form, _project_form, the mail route, the footer. Replaced: Baserow, the
stored form, the link, the key, the registry and the relay.

  python3 backend/scripts/test_t2740.py
"""
import json
import os
import sys

from fastapi import HTTPException

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from backend import mail_smtp, mailer, public_demo, tenant_manager  # noqa: E402
from backend import router_automation_email as E, router_public_form as R  # noqa: E402

FAILS = []


def check(name, cond, extra=None):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else "  -> %r" % (extra,)))
    if not cond:
        FAILS.append(name)


# ── 1. the update link ───────────────────────────────────────────────────────
NAMES = ("Phone", "Margin", "Order no", "Empty", "Customer")
FIELDS = [{"id": i + 1, "name": n, "type": "link_row" if n == "Customer" else "text"} for i, n in enumerate(NAMES)]
ROW = {"Phone": "555", "Margin": "SECRET-42", "Order no": "Z-7", "Empty": None, "Customer": [{"id": 1, "value": "ACME"}]}


def widget(i, **cfg):
    return {"type": "field", "config": {"fieldId": "field_%d" % i, **cfg}}


FORM = {"formId": "f", "name": "F", "widgets": {
    "a": widget(1), "b": widget(2, locked=True, defaultValue="x"), "c": widget(3, locked=True, showLocked=True),
    "d": widget(4, locked=True), "e": widget(5)}}
LINK = {}
R._rate_limit = lambda request: None
R._load_link = lambda token: LINK
R._guard_public = lambda link, request: None
R._login_gate = lambda link, request: None
R.update_author_wall = lambda link, proj, detail: None
R._load_form = lambda *a, **k: FORM
R._fields_for = lambda tid: FIELDS
R._row_for = lambda tid, rid: ROW
R._field_meta_for = lambda tid, tenant: {}
R._uses.is_full = lambda link: False
R._guard.issue = lambda link: {}


def opened(**link):
    LINK.clear()
    LINK.update({"id": 1, "tenant_id": "t", "table_id": 7, "row_id": 5, "mode": "update", "created_by": "a@x",
                 "form_id": "f", "editable_fields": ["Phone"], "context_fields": [], "prefill": {}, **link})
    return R.get_public_form("tok", None)


out = opened()
shown = {c["name"]: c["display"] for c in out["context"]}
check("switch off: the locked value is not in the answer", "SECRET-42" not in json.dumps(out), out)
check("...nor the name of the field, with a value or without", not {"Margin", "Empty"} & set(shown), shown)
check("switch on: listed with the value of the record", shown.get("Order no") == "Z-7", shown)
check("a free field the page cannot edit is listed as before", shown.get("Customer") == "ACME", shown)
check("the editable field has its value as before", [(f["name"], f["value"]) for f in out["fields"]] == [("Phone", "555")], out["fields"])
out = opened(form_id=None, context_fields=["Margin"])
check("fields picked by hand to be seen are shown as before", [c["display"] for c in out["context"]] == ["SECRET-42"], out["context"])

# ── 2. the footer ────────────────────────────────────────────────────────────
os.environ.pop("EDABLO_LANGUAGE", None)
SENT, COMPANY = [], {"name": "Tom & <b>Co</b>\r\nBcc: x"}
TO = []
E._verify_automation_key = lambda request, scope: {"tenant_id": "t", "id": 1, "created_by": "u"}
E.ip_key = lambda request: "ip"
E.log_change = lambda *a, **k: None
E.mailer.deliver = lambda to, subject, html="", text="": (SENT.append((html, text)), TO.append(to), (mailer.DELIVERED, ""))[-1]
public_demo.mail_blocked = lambda t: False
tenant_manager.get_tenant = lambda tid: dict(COMPANY) if COMPANY else None


def send(lang=None, **body):
    SENT.clear()
    TO.clear()
    req = type("Req", (), {"headers": {"accept-language": lang} if lang else {}})()
    E.automation_email(req, {"to": "a@example.com", "subject": "S", **body})
    return SENT[0]


html, text = send(body="Hello\n")
check("plain text: the name stands as it is, on one line", (html, text) == ("", "Hello\n\n--\nTom & <b>Co</b> Bcc: x"), text)
html, text = send("pl", html=True, body="<p>Hi</p>")
check("HTML: the name is text, in the language of the step", text == "" and html.startswith("<p>Hi</p><p lang=\"pl\"")
      and html.endswith(">Nadawca: Tom &amp; &lt;b&gt;Co&lt;/b&gt; Bcc: x</p>"), html)
html, _ = send(parts=[{"html": "<p>"}, {"text": "5 < 6"}, {"html": "</p>"}])
check("HTML in parts has it too", html.startswith("<p>5 &lt; 6</p><p style=") and ">Tom &amp;" in html and "Sent by" not in html, html)
html, _ = send("en", html=True, body="<html><body><p>Hi</p></BODY ></html>")
check("a whole page: inside the body", html.startswith("<html><body><p>Hi</p><p lang") and html.endswith("</p></BODY ></html>"), html)
check("the text part made from the HTML has the line", "Tom & <b>Co</b> Bcc: x" in mail_smtp._as_text(html), mail_smtp._as_text(html))
for lang, words in (("de", "Gesendet von"), ("es", "Enviado por"), ("it", "Inviato da"), ("en", "Sent by"), ("fr", "--\nTom"), ("*/*", "--\nTom")):
    check("language %s" % lang, words in send(lang, body="x")[1])
os.environ["EDABLO_LANGUAGE"] = "pl"
E.is_single = lambda: True
check("a step without a language, one company's own server: its language", "Nadawca: Tom" in send(body="x")[1])
check("...the language of the step wins", "Gesendet von" in send("de", body="x")[1])
os.environ["EDABLO_LANGUAGE"] = "en"
check("...English there is the default, not an answer: the name alone", "--\nTom" in send(body="x")[1])
os.environ["EDABLO_LANGUAGE"] = "pl"
E.is_single = lambda: False
check("a server with many companies: its language is not theirs", "--\nTom" in send(body="x")[1])
COMPANY = {}
check("no name: the mail as before", send(body="x\n")[1] == "x\n" and send(html=True, body="<p>x</p>")[0] == "<p>x</p>")


# ── 3. one value, at most one address ────────────────────────────────────────
def to_of(*parts):
    try:
        send(to=None, to_parts=list(parts), body="x")
        return list(TO)
    except HTTPException as e:
        return (e.status_code, e.detail, len(TO))


V, W = (lambda v: {"value": v}), (lambda v: {"typed": v})
check("one value, one address", to_of(V("a@example.com")) == ["a@example.com"])
check("a comma or a line end after it is not a second one", to_of(V(" a@example.com,\n")) == ["a@example.com"])
check("typed ones may be several, with values between", to_of(W("a@example.com, b@example.com;"), V("c@example.com"), W(", "), V("d@example.com"))
      == ["a@example.com", "b@example.com", "c@example.com", "d@example.com"])
check("an address put together from typed text and a value", to_of(V("anna"), W("@example.com")) == ["anna@example.com"])
check("an empty value next to a typed address", to_of(W("a@example.com, "), V(None)) == ["a@example.com"])
for bad in ("a@example.com, b@example.com", "a@example.com;b@example.com", "a@example.com b@example.com", "a@example.com\nb@example.com"):
    got = to_of(W("ok@example.com, "), V(bad))
    check("several in one value %r: nobody gets the mail, and the reason says why" % bad,
          got[0] == 422 and got[2] == 0 and "only one address" in got[1] and " ".join(bad.split()) in got[1], got)
got = to_of(W("a@"), V("example.com,b@example.com"))
check("a second address hidden behind typed text", got[0] == 422 and got[2] == 0, got)
check("an empty value alone: no recipient", to_of(V(""))[:2] == (422, "No recipient - the To field resolved to nothing."))
check("a shape that is not ours is refused", [to_of({"x": "a@example.com"})[0], to_of("a@example.com")[0]] == [422, 422])
send(to="a@example.com, b@example.com", body="x")
check("a step saved earlier works as before", TO == ["a@example.com", "b@example.com"], TO)

print("%d FAILED" % len(FAILS) if FAILS else "all passed")
sys.exit(1 if FAILS else 0)
