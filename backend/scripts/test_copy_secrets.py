#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2636 -- secrets inside addresses and texts of automation steps never reach a copy.

  A. every kind of made-up secret, in the path, the query, a header, the body, a label:
     gone from the frozen automation, and named without its value;
  B. ordinary addresses and texts stay letter for letter;
  C. a key cut in two inside concat() is still found, the formula stays a formula;
  D. cleaning twice changes nothing; a hostile long text does not hang it;
  E. what cannot be recognised stays -- and the README says so.

Every secret here is made up and put together from pieces, so check_secrets and the scanners
of GitHub do not take it for a real one.
"""
import json
import os
import sys
import time

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from backend import copy_automations as ca  # noqa: E402
from backend import copy_package as cp  # noqa: E402
from backend import copy_secrets as cs  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else " -- %s" % (detail,)))
    if not cond:
        FAILS.append(name)


def f(text, mode="simple"):
    return {"formula": text, "mode": mode, "version": "0.1"}


def j(*parts):
    return "".join(parts)


TG = j("712345", "6789:", "AAF-madeUp_Tok", "en01234567", "89abcdefXY")
MAKE = j("k3v9x2m7", "q1w8e5r4", "t6y0u3i2o9p7")
SLACK = j("T00MADE", "UP1/B00MADEUP2/", "m4d3Upm4d3Upm4d3Up99aa")
STRIPE = j("sk_", "live_", "51MadeUp0000", "abcdEFGH1234")
UUID = "3f2a9c1e-5b7d-4e8f-9a0b-1c2d3e4f5a6b"
PLAIN = j("8c1f", "0a9d7e", "4b2c6f", "5a3e1d")

ADDRESSES = [
    ("Telegram", "https://api.telegram.org/bot%s/sendMessage" % TG, TG),
    ("Telegram, short", "https://api.telegram.org/bot12:abc/sendMessage", "12:abc"),
    ("Telegram, encoded", "https://api.telegram.org/bot%s/sendMessage" % TG.replace(":", "%3A"), TG.split(":")[1]),
    ("Make", "https://hook.eu1.make.com/%s" % MAKE, MAKE),
    ("Slack", "https://hooks.slack.com/services/%s" % SLACK, "m4d3Up"),
    ("Discord", "https://discord.com/api/webhooks/123456789012345678/%s" % MAKE, MAKE),
    ("Teams", "https://acme.webhook.office.com/webhookb2/%s@%s/IncomingWebhook/x" % (UUID, UUID), UUID),
    ("Zapier", "https://hooks.zapier.com/hooks/catch/1234567/b3madeup/", "b3madeup"),
    ("IFTTT", "https://maker.ifttt.com/trigger/go/with/key/abcDEFgh", "abcDEFgh"),
    ("healthcheck", "https://hc-ping.com/%s" % UUID, UUID),
    ("UUID in a path", "https://flows.example.com/run/%s/start" % UUID, UUID),
    ("hex in a path", "https://api.example.com/v1/%s/items" % PLAIN, PLAIN),
    ("short value after /key/", "https://api.example.com/v1/key/ab12cd/items", "ab12cd"),
    ("letters only, mixed case", "https://api.example.com/x/QwErTyUiOpAsDfGhJkLzXc", "QwErTyUiOp"),
    ("query sig", "https://api.example.com/run?sig=ab%2Bcd%3D&lang=en", "ab%2Bcd"),
    ("query without a name", "https://api.example.com/run?%s" % PLAIN, PLAIN),
    ("encoded query value", "https://api.example.com/run?x=ab12%2Bcd34ef56gh78%3D", "ab12"),
    ("Stripe style in a path", "https://api.example.com/%s/charge" % STRIPE, STRIPE),
    ("user and password", "https://joe:hunter2@example.com/x", "hunter2"),
    ("fragment", "https://example.com/x#access_token=ab12", "ab12"),
]

TEXTS = [
    ("Stripe style", "charge with %s please" % STRIPE, STRIPE),
    ("unquoted number", '{"pin_token": 12345, "n": 1}', "12345"),
    ("unquoted, escaped quotes", '{\\"pin_token\\": 12345}', "12345"),
    ("quoted", '{"password": "hunter2"}', "hunter2"),
    ("quoted, with an escaped quote inside", '{"password": "hun\\"ter2"}', "ter2"),
    ("quoted, escaped quotes", '{\\"password\\": \\"hunter2\\"}', "hunter2"),
    ("single quotes", "{'secret': 'hunter2'}", "hunter2"),
    ("list", '{"tokens": ["ab1", "cd2"]}', "ab1"),
    ("name and value", '{"name": "X-Api-Key", "value": "hunter2"}', "hunter2"),
    ("form text", "user=joe&token=abc&x=1", "token=abc"),
    ("yaml", "api_key: ab12cd", "ab12cd"),
    ("Polish name", "hasło: tajne77", "tajne77"),
    ("xml", "<soap:Password type='x'>hunter2</soap:Password>", "hunter2"),
    ("bearer", "Authorization: Bearer %s" % PLAIN, PLAIN),
    ("Telegram in a text", "token of the bot is %s" % TG, TG),
    ("random under an ordinary name", '{"chave": "%s"}' % PLAIN, PLAIN),
    ("webhook address in a text", "post it to https://hooks.slack.com/services/%s now" % SLACK, "m4d3Up"),
    ("address with escaped slashes", '{"u": "https:\\/\\/api.example.com\\/%s\\/x"}' % PLAIN, PLAIN),
    ("private key", j("-----BEGIN ", "PRIVATE KEY-----\nMADEUP\n-----END ", "PRIVATE KEY-----"), "MADEUP"),
    ("AWS", j("AKIA", "MADEUP0MADEUP012"), "MADEUP0"),
]

ORDINARY_ADDRESSES = [
    "https://api.example.com/v1/items", "https://api.example.com/v2/customers/12345/orders?page=2&lang=en",
    "https://shop.example.com/create-invoice-from-order-2026", "https://example.com/reports/2026-12-26/summary.json",
    "https://graph.facebook.com/v19.0/1234567890123456/messages", "https://example.com/auth/v1/login",
    "https://login.example.com/oauth2/token", "https://example.com/getCustomerInvoiceById/77",
    "https://example.com/Order%20list%202026%20final", "https://api.example.com:443/internationalization/eu-west-1/",
    "https://example.com/keys/list", "https://dev.example.test/api/automations/email",
]

ORDINARY_TEXTS = [
    "Basic information about the order", "Password: ask Anna", "The author: Jan Kowalski", '{"author": "Jan", "keyword": "pump"}',
    '{"max_tokens": 1000, "model": "gpt-4o-mini-2024-07-18"}', "Order PRJ.9720, version rev2_v3.pdf", "2026-12-26T10:00:00.000Z",
    "Pay to PL61109010140000071219812874 within 14 days", "row 3f2a9c1e-5b7d-4e8f-9a0b-1c2d3e4f5a6b", '{"auth": true, "token": null}',
    "<b>Dear customer</b>, see https://example.com/orders/12345?lang=en for details.", "a@example.com, +48 000 700 800",
    '{"id": 42, "name": "Pump 12", "price": 99.5}', "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAAB",
]


def step(**service):
    return [{"id": 1, "type": "http_request", "label": service.pop("label", ""), "service": service}]


def frozen(**service):
    version, left = ca.clean_version(step(**service), {"0": 1, "1": {}})
    return json.dumps(version, ensure_ascii=False), [x["setting"] for x in left], version


def part_a():
    for name, url, secret in ADDRESSES:
        for how, value in (("fixed", f("'%s'" % url)), ("raw", f(url, "raw"))):
            text, left, _ = frozen(url=value)
            check("A address, %s (%s)" % (name, how), secret not in text and left == ["address"], (text, left))
        text, left, _ = frozen(body_content=f("'see %s'" % url))
        check("A the same address inside a body: %s" % name, secret not in text and left == ["body"], (text, left))
    for name, body, secret in TEXTS:
        lit = "'%s'" % body.replace("'", "\\'")
        for where, setting in (("body_content", "body"), ("subject", "subject")):
            text, left, _ = frozen(**{where: f(lit)})
            check("A %s, %s" % (setting, name), secret not in text and left == [setting], (text, left))
        text, left, _ = frozen(body_content=f(body, "raw"))
        check("A raw body, %s" % name, secret not in text and left == ["body"], (text, left))
        text, left, _ = frozen(label=body)
        check("A label, %s" % name, secret not in text and left == ["label"], (text, left))
    for name, value in (("Stripe", STRIPE), ("Telegram", TG), ("Make", MAKE), ("number", "12345")):
        pair = lambda key: [{"key": key, "value": f("'%s'" % value)}]  # noqa: E731
        text, left, _ = frozen(headers=pair("X-Whatever"), query_params=pair("pin_token"), form_data=pair("pin_token"))
        check("A header, query and form field, %s" % name, value not in text
              and left == ["header X-Whatever", "query pin_token", "form field pin_token"], (text, left))
        if name != "number":
            text, left, _ = frozen(query_params=pair("q"), form_data=pair("q"), headers=pair("User-Agent"))
            check("A the same under an ordinary name, %s" % name, value not in text and len(left) == 3, (text, left))


def part_b():
    for url in ORDINARY_ADDRESSES:
        value = f("'%s'" % url)
        _, left, version = frozen(url=value)
        check("B ordinary address stays: %s" % url, left == [] and version["steps"][0]["service"]["url"] == value, (left, version))
        check("B and inside a text", cs.clean_text("see %s now" % url) == "see %s now" % url, cs.clean_text("see %s now" % url))
    for body in ORDINARY_TEXTS:
        value = f("'%s'" % body)
        _, left, version = frozen(body_content=value)
        check("B ordinary text stays: %s" % body[:50], left == [] and version["steps"][0]["service"]["body_content"] == value, (left, version))
    for formula in ("concat('https://api.x.com/items/', get('previous_node.11.0.field_123456'), '/edit')",
                    "get('previous_node.21.body.token')", "if(equal(get('current_iteration.14.item.field_12'), 'x'), 'a', 'b')",
                    "concat('{\"to\": \"', get('previous_node.11.0.field_1'), '\", \"n\": ', get('previous_node.11.0.id'), '}')"):
        value = f(formula)
        _, left, version = frozen(url=value, body_content=value)
        check("B a formula stays: %s" % formula[:40], left == [] and version["steps"][0]["service"]["url"] == value, (left, version))
    uid = {"edges": [{"uid": UUID, "label": "big", "condition": f("greater_than(get('previous_node.11.0.field_2'), 10)")}]}
    _, left, version = frozen(**uid)
    check("B the number of a branch stays", left == [] and version["steps"][0]["service"] == uid, version)


def part_c():
    cut = f("concat('https://api.telegram.org/bot%s', '%s/sendMessage?chat_id=', get('previous_node.1.id'))" % (TG[:14], TG[14:]))
    text, left, version = frozen(url=cut)
    got = version["steps"][0]["service"]["url"]["formula"]
    check("C a token cut in two is found, the data stays", TG[:14] not in text and TG[14:] not in text and left == ["address"]
          and got == "concat('https://api.telegram.org/bot/sendMessage?chat_id=', '', get('previous_node.1.id'))", got)
    text, left, _ = frozen(url=f("concat('https://n8n.example.com/', 'webhook/', 'abc')"))
    check("C a webhook address built from pieces is emptied", "abc" not in text and left == ["address"], text)
    text, left, _ = frozen(url=f("concat('https://api.example.com/', get('previous_node.1.id'), '/%s')" % PLAIN))
    check("C a key after a value from the data", PLAIN not in text and "previous_node.1.id" in text, text)
    text, left, _ = frozen(url=f("concat('https://x.example.com/a?q=', get('previous_node.1.id'), '&token=ab')"))
    check("C a query after a value from the data", "token=ab" not in text and "token=" in text, text)
    text, left, _ = frozen(body_content=f("concat('{\"token\": \"', 'hunter2', '\", \"a\": ', get('previous_node.1.id'), '}')"))
    check("C a named value in the next piece of a body", "hunter2" not in text and left == ["body"], text)
    text, left, _ = frozen(body_content=f("if(get('previous_node.1.id'), '%s', 'no')" % STRIPE))
    check("C the branches of if() are not glued together", "if(get('previous_node.1.id'), '', 'no')" in text and STRIPE not in text, text)
    text, left, _ = frozen(body_content=f('{"token": "hunter2"} it\'s'))
    check("C a text that is no formula is read as text", "hunter2" not in text, text)
    text, left, _ = frozen(body_content=f('concat("token=", "hunter2")'))
    check("C double quotes", "hunter2" not in text, text)


def part_d():
    for name, value, _ in ADDRESSES:
        once = cs.clean_address(f("'%s'" % value))[0]
        check("D twice is once: %s" % name, cs.clean_address(once) == (once, False), (once, cs.clean_address(once)))
    for name, value, _ in TEXTS:
        once = cs.clean_text(value)
        check("D twice is once: %s" % name, cs.clean_text(once) == once, (once, cs.clean_text(once)))
    for name, text in (("letters", "a" * 60000), ("key", "key" * 20000), ("quotes", '"key": "' * 8000), ("tags", "<key " * 12000),
                       ("slashes", "https://x.pl/" + "a/" * 30000), ("backslashes", "\\" * 60000), ("dashes", "a-" * 30000),
                       ("backslash and quote", '\\"' * 30000), ("begin", "-----BEGIN " * 5000), ("spaces", "key" + " " * 60000)):
        t0 = time.monotonic()
        cs.clean_text(text)
        cs.clean_formula(f("'%s'" % text.replace("\\", "")))
        took = time.monotonic() - t0
        check("D a long text of %s takes under 5 s" % name, took < 5, took)


def part_e():
    check("E a short secret under an ordinary name stays: it cannot be told", "1234" in cs.clean_text('{"code": "1234"}'))
    m = {"tenant": "acme", "snapshot_at": "x", "tables": [], "attachments": {"count": 0, "included": True, "missing": []},
         "interfaces_included": True, "warnings": [], "automations": {"included": True, "left_out": []}}
    text = " ".join(cp.readme(m).split())
    check("E and the README says so", "cannot be recognised" in text and "look through" in text.lower(), text)
    m["automations"] = {"included": False, "left_out": []}
    check("E a copy without automations does not speak of them", "cannot be recognised" not in cp.readme(m))


if __name__ == "__main__":
    for part in (part_a, part_b, part_c, part_d, part_e):
        part()
    print("\n%d FAILED: %s" % (len(FAILS), FAILS) if FAILS else "\nALL PASS")
    sys.exit(1 if FAILS else 0)
