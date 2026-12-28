#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2559: the invitation and password-reset mails in five languages; the language
comes with the request and anything unknown means English.

Run: python3 backend/scripts/test_t2559_mail_languages.py
     ... --dump DIR   also writes every mail as <name>.html / .txt / .eml
"""
import os
import re
import string
import sys
from email import message_from_bytes, policy

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, _ROOT)
os.environ.setdefault("BASEROW_URL", "http://localhost")

from backend import mail_smtp, mail_texts as T, mailer  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(f"  {'ok  ' if cond else 'FAIL'} {name} {'' if cond else detail}")
    if not cond:
        FAILS.append(name)


def fields(s):
    return sorted({f for _, f, _, _ in string.Formatter().parse(s) if f})


print("the five tables match")
check("languages", tuple(T.TEXTS) == T.LANGS == ("en", "pl", "de", "es", "it"), tuple(T.TEXTS))
for code in T.LANGS:
    table, en = T.TEXTS[code], T.TEXTS["en"]
    check(f"{code}: same keys", table.keys() == en.keys(), set(table) ^ set(en))
    check(f"{code}: same placeholders",
          all(fields(table[k]) == fields(en[k]) for k in en if k in table))
    if code != "en":
        same = [k for k in en if table.get(k) == en[k]]
        check(f"{code}: nothing left in English", not same, same)

print("which language")
for given, want in (("pl", "pl"), (" DE ", "de"), ("it", "it"), (None, "en"), ("", "en"),
                    ("fr", "en"), ("pl-PL", "en"), ("../pl", "en"), (7, "en"), (["pl"], "en")):
    check(f"{given!r} -> {want}", T.mail_lang(given) == want, T.mail_lang(given))

print("the messages")
URL = "https://acme.example.com/panel/invite/tok_ABC-123"
WS = "Zażółć Gęsia Müller"
KINDS = {
    "invite": lambda lang, ws: mailer.invite_message(URL, ws, False, lang),
    "owner": lambda lang, ws: mailer.invite_message(URL, ws, True, lang),
    "reset": lambda lang, ws: mailer.reset_message(URL, ws, lang),
}
DUMP = sys.argv[sys.argv.index("--dump") + 1] if "--dump" in sys.argv else ""
for code in T.LANGS:
    for kind, make in KINDS.items():
        for ws in (WS, ""):
            m = make(code, ws)
            whole = m["subject"] + m["text"] + m["html"]
            tag = f"{code}-{kind}{'' if ws else '-nows'}"
            check(f"{tag}: link in both parts, no placeholder left",
                  URL in m["text"] and f'href="{URL}"' in m["html"]
                  and not re.search(r"\{(ws|url|what)\}", whole))
            check(f"{tag}: marked {code}", m["html"].startswith(f'<div lang="{code}">'))
            eml = mail_smtp.build("edablo@example.com", "a@example.com", **m).as_bytes()
            back = message_from_bytes(eml, policy=policy.default)
            check(f"{tag}: subject and text survive SMTP",
                  str(back["Subject"]) == m["subject"]
                  and back.get_body(("plain",)).get_content().strip() == m["text"].strip())
            if DUMP:
                os.makedirs(DUMP, exist_ok=True)
                for ext, body in (("html", m["html"]), ("txt", m["subject"] + "\n\n" + m["text"])):
                    with open(os.path.join(DUMP, f"{tag}.{ext}"), "w", encoding="utf-8") as fh:
                        fh.write(body)
                with open(os.path.join(DUMP, f"{tag}.eml"), "wb") as fh:
                    fh.write(eml)

check("unknown language reads as English",
      mailer.reset_message(URL, WS, "fr") == mailer.reset_message(URL, WS, "en"))
check("English subjects as before",
      mailer.invite_message(URL, "Acme")["subject"] == "Your edablo account for Acme — set your password"
      and mailer.reset_message(URL)["subject"] == "Reset your edablo password")
check("a company name stays text", "<b>x</b>" not in mailer.invite_message(URL, "<b>x</b>", lang="pl")["html"])

print("senders pass the language on")
SENT = []
mailer.send_email = lambda to, subject, html="", text="": SENT.append(subject) or True
mailer.invite_url = lambda tenant, token: URL
mailer.send_invite_email("t", "a@example.com", "tok", lang="pl")
mailer.send_reset_email("t", "a@example.com", "tok", lang="de")
mailer.send_reset_email("t", "a@example.com", "tok")
check("subjects", SENT == ["Twoje konto edablo — ustaw hasło",
                           "Ihr edablo-Passwort zurücksetzen",
                           "Reset your edablo password"], SENT)

print("forgot-password: one answer, known address or not")
from backend import public_demo, router_auth as ra, tenant_context  # noqa: E402

SUBMITTED = []
ra._RESET_POOL = type("P", (), {"submit": lambda self, fn, *a: SUBMITTED.append(a)})()
ra._forgot_throttled = lambda key: False
ra.client_ip = lambda request: "203.0.113.9"
public_demo.mail_blocked = lambda tenant: False
tenant_context.request_host = lambda request: "acme.example.com"
tenant_context.tenant_id_from_host = lambda host: "acme"
answers = [ra.forgot_password(ra.ForgotPasswordRequest(email=e, lang=lang), None)
           for e, lang in (("known@example.com", "pl"), ("nobody@example.com", "pl"),
                           ("known@example.com", "xx"), ("known@example.com", None))]
check("same body for every address and language", answers == [{"ok": True}] * 4, answers)
check("language reaches the background sender",
      [a[-1] for a in SUBMITTED] == ["pl", "pl", "xx", None], SUBMITTED)

print("from the request body to the mailer, endpoint by endpoint")
# The bodies are what the panel posts (JSON), parsed by the endpoint's own model.
from backend import router_customers as rc, router_provision as rp  # noqa: E402

SENT.clear()
mailer.invite_url = lambda tenant, token: URL
REC = {"row_id": 1, "tenant_id": "acme", "email": "new@example.com"}
rp.require_owner = lambda current: None
rp.get_tenant = lambda tid: {"name": "Acme"}
rp._safe_tenant = lambda tid: tid
rp.get_tenant_user = lambda *a: None
rp.tenant_users_table = lambda tid: (5, {"email": "e", "role": "r", "name": "n", "active": "a"})
rp.validate_role_list = lambda roles: roles
rp._add_row = lambda *a: 1
rp.set_user_secret = lambda *a, **k: None
rp.invalidate_tenant_cache = lambda: None
rp.is_dev_tenant = lambda tid: False
rp.hash_password = lambda pw: "h"
rp.security_alerts.role_granted = lambda *a, **k: None
rp.invite_tokens.create_for_row = lambda *a: "tok"
rp.baserow_identity.tenant_workspace_id = lambda tid: None
rp._require_owner_for_user = lambda current, email: (REC, 5, {})
ME = {"tenant_id": "acme", "session": {"login": "boss@example.com"}}
body = {"tenant_id": "acme", "email": "new@example.com", "roles": ["role1"], "name": "N"}
rp.provision_user(rp.ProvisionUserRequest.model_validate({**body, "lang": "pl"}), ME)
rp.provision_user(rp.ProvisionUserRequest.model_validate(body), ME)
rp.new_invite(rp.UserAccessRequest.model_validate({"email": "new@example.com", "lang": "it"}), ME)
check("Users: invite and new invite link use the inviter's language",
      SENT == ["Twoje konto edablo dla Acme — ustaw hasło",
               "Your edablo account for Acme — set your password",
               "Il tuo account edablo per Acme — imposta la password"], SENT)

SENT.clear()
rc._require_edablo_owner = lambda current: None
rc.is_management_tenant = lambda tid: False
rc.get_tenant = lambda tid: {"name": "Acme"}
rc._RESET.require = lambda *a, **k: None
rc.tenant_users_table = lambda tid: (5, {"email": "e"})
rc.list_tenant_users = lambda tid: [{"row_id": 1, "active": True, "role": "owner",
                                     "email": "owner@example.com"}]
rc.invite_tokens.create_for_row = lambda *a: "tok"
rc.revoke_other_sessions = lambda *a: None
rc.send_customer_reset_ep(rc.SendResetRequest.model_validate({"tenant_id": "other", "lang": "es"}),
                          {"tenant_id": "edablo"})
check("Customers: reset link", SENT == ["Restablece tu contraseña de edablo en Acme"], SENT)

CORE = {}
rc._do_provision_tenant = lambda **kw: CORE.update(kw) or {"ok": True}
rc.add_customer_ep(rc.AddCustomerRequest.model_validate(
    {"name": "Acme", "subdomain": "acme", "owner_email": "o@example.com",
     "language": "pl", "lang": "de"}), {"tenant_id": "edablo"})
check("Customers: add passes the operator's language to the mail, not the company's",
      (CORE.get("language"), CORE.get("mail_lang")) == ("pl", "de"), CORE)

SENT.clear()
from backend import invite_tokens, tenant_manager as tm  # noqa: E402
tm.get_tenant_user = lambda *a: {"active": True}
tm.tenant_users_table = lambda tid: (5, {"email": "e"})
tm.get_tenant = lambda tid: {"name": "Acme"}
rp._find_user_row_id = lambda *a: 1
invite_tokens.create_for_row = lambda *a: "tok"
SUBMITTED[0][0](*SUBMITTED[0][1:])                 # what the pool would run
check("Forgot password: the background half mails in the page's language",
      SENT == ["Zresetuj hasło do edablo dla Acme"], SENT)

print("\nFAILED: %d" % len(FAILS) if FAILS else "\nall passed")
sys.exit(1 if FAILS else 0)
