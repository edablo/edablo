#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2407 / T2408 / T2412: the pure parts of the security fixes, no network, no DB.

Run: python3 backend/scripts/test_t2407_security.py

  automation_url_guard -- where an automation HTTP step may point (save time)
  router_trash_api.reinsert_payload -- field_<id> snapshots go without user_field_names
  router_provision._is_owner -- 'owner' among several roles
  router_ai_chat slots -- a third parallel chat of one person is refused
  automation_email_keys.email_key_in -- the mail key of a node is found for revoking
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
# The installation's own domains and addresses come from the environment (public build).
os.environ["TENANT_WEBHOOK_DENY_DOMAINS"] = "own.test"
os.environ["TENANT_WEBHOOK_DENY_IPS"] = "192.0.2.10,192.0.2.20"

from backend import automation_url_guard as g   # noqa: E402

failed = 0


def ok(name, cond):
    global failed
    print(("  ok  " if cond else "  FAIL ") + name)
    if not cond:
        failed += 1


def refused(field, own=None, resolve=None):
    try:
        g.check_step_url(field, own_base=own, resolve=resolve or (lambda h: ["93.184.215.14"]))
        return None
    except g.StepUrlRefused as exc:
        return str(exc)


def f(formula, mode="simple"):
    return {"formula": formula, "version": "0.1", "mode": mode}


OWN = "https://trial2.own.test"
print("automation_url_guard")
ok("empty step passes", refused(f("")) is None)
ok("public https literal passes", refused(f("'https://api.example.com/x'")) is None)
ok("concat with fixed host passes",
   refused(f("concat('https://api.example.com/items/', get('data_source.x'))")) is None)
ok("host from data refused", "must start with a fixed" in (refused(f("get('data_source.url')")) or ""))
ok("concat without slash after host refused",
   refused(f("concat('https://api.example.com', get('x'))")) is not None)
ok("ftp refused", "https://" in (refused(f("'ftp://example.com/x'")) or ""))
ok("userinfo refused", "user name" in (refused(f("'https://a:b@example.com/x'")) or ""))
ok("odd port refused", "standard port" in (refused(f("'https://example.com:8443/x'")) or ""))
ok("our domain refused", "edablo" in (refused(f("'https://n8n.own.test/webhook/x'")) or ""))
ok("other tenant mail route refused",
   refused(f("'https://trial6.own.test/api/automations/email'"), own=OWN) is not None)
ok("own mail route passes (LIVE shape)",
   refused(f("'https://trial2.own.test/api/automations/email'"), own=OWN) is None)
ok("own host, other path refused",
   refused(f("'https://trial2.own.test/api/baserow/tables'"), own=OWN) is not None)
ok("loopback literal refused", refused(f("'http://127.0.0.1/x'")) is not None)
ok("metadata IP refused", refused(f("'http://169.254.169.254/latest'")) is not None)
ok("our production IP refused", refused(f("'https://192.0.2.10/x'")) is not None)
ok("name resolving to private refused",
   refused(f("'https://evil.example/x'"), resolve=lambda h: ["10.0.0.5"]) is not None)
ok("unresolvable refused", "could not be resolved" in
   (refused(f("'https://nx.example/x'"), resolve=lambda h: []) or ""))
ok("localhost name refused", refused(f("'http://localhost/x'")) is not None)
ok("raw mode is checked whole", refused(f("http://127.0.0.1/", mode="raw")) is not None)
ok("escaped quote in literal still parsed",
   refused(f(r"'https://api.example.com/it\'s'")) is None)
try:
    g.require_step_url({"url": f("'http://127.0.0.1/'")}, None, resolve=lambda h: [])
    ok("require_step_url answers 422", False)
except Exception as exc:   # noqa: BLE001
    ok("require_step_url answers 422", getattr(exc, "status_code", None) == 422
       and exc.detail["code"] == "backend_generic")
ok("service without url not checked", g.require_step_url({"to": "x"}, None) is None)

print("trash reinsert payload")
from backend.router_trash_api import reinsert_payload   # noqa: E402
p, by_name = reinsert_payload({"id": 4, "order": "1.0", "field_11": "a", "field_12": 3})
ok("field_<id> snapshot drops id/order", p == {"field_11": "a", "field_12": 3})
ok("field_<id> snapshot posted WITHOUT user_field_names", by_name is False)
p, by_name = reinsert_payload({"id": 4, "Name": "a"})
ok("title-keyed snapshot keeps user_field_names", by_name is True and p == {"Name": "a"})

# T2726: a password's mask (or an old hash) in the history is not its value
p, by_name = reinsert_payload({"id": 4, "field_11": "a", "field_13": "\u2022" * 8}, {"field_13", "Code"})
ok("the mask of a password is not written back", p == {"field_11": "a"} and by_name is False)
p, by_name = reinsert_payload({"id": 4, "Name": "a", "Code": "pbkdf2$x"}, {"field_13", "Code"})
ok("nor an old hash under the field's title", p == {"Name": "a"} and by_name is True)
p, _n = reinsert_payload({"field_11": "\u2022" * 8}, {"field_13", "Code"})
ok("eight bullets in a text field are its text", p == {"field_11": "\u2022" * 8})

print("last owner with several roles")
from backend.tenant_users import has_owner_role as _is_owner   # noqa: E402
ok("owner as last of two roles", _is_owner({"role": "owner", "roles": ["biuro", "owner"]}))
ok("owner as FIRST of two roles (was missed)", _is_owner({"role": "biuro", "roles": ["owner", "biuro"]}))
ok("no owner", not _is_owner({"role": "biuro", "roles": ["biuro"]}))
ok("legacy scalar role", _is_owner({"role": "owner"}))

print("ai chat concurrency")
from backend import router_ai_chat as chat   # noqa: E402
cur = {"tenant_id": "t2407test", "session": {"login": "a@example.com"}, "user": {"name": "a"}}
held = []
try:
    held.append(chat._open_slots(cur))
    held.append(chat._open_slots(cur))
    try:
        chat._open_slots(cur)
        ok("third parallel chat of one person refused", False)
    except Exception as exc:   # noqa: BLE001
        ok("third parallel chat of one person refused", getattr(exc, "status_code", None) == 429)
finally:
    for slots in held:
        for s in slots:
            s.release()
again = chat._open_slots(cur)
ok("slots come back after release", len(again) == 2)
for s in again:
    s.release()

print("automation mail key of a node")
from backend.automation_email_keys import email_key_in as _email_key_in   # noqa: E402
node = {"service": {"type": "http_request",
                    "url": {"formula": "'https://x.example.com/api/automations/email'"}, "headers": [
    {"key": "X-Automation-Key", "value": {"formula": "'edak_abc'", "mode": "simple"}}]}}
ok("key read from the header formula", _email_key_in(node) == "edak_abc")
ok("node without header -> None", _email_key_in({"service": {"type": "http_request"}}) is None)

print("current password behind the sign-in counter")
from backend import attempt_guard as ag   # noqa: E402
k = "t2407test:pw@example.com"
ok("right password passes", ag.password_ok_guarded(k, lambda: True) is True)
res = [ag.password_ok_guarded(k, lambda: False) for _ in range(ag.SIGN_IN_ACCOUNT.max_fails)]
ok("wrong password answers False", res[0] is False)
try:
    ag.password_ok_guarded(k, lambda: True)
    ok("locked account answers 429 even with the right password", False)
except Exception as exc:   # noqa: BLE001
    ok("locked account answers 429 even with the right password",
       getattr(exc, "status_code", None) == 429 and "Retry-After" in (exc.headers or {}))
ag.SIGN_IN_ACCOUNT.passed(k)

print("FAILED %d" % failed if failed else "all assertions passed")
sys.exit(1 if failed else 0)
