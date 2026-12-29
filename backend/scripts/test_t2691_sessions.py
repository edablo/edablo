#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2691 -- a sign-out note lives as long as the session it ends could have, and the
public demo login is paced.

  python3 backend/scripts/test_t2691_sessions.py
"""
import atexit
import os
import shutil
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
_DIR = tempfile.mkdtemp(prefix="t2691_")
atexit.register(shutil.rmtree, _DIR, ignore_errors=True)
os.environ["SESSION_FILE"] = os.path.join(_DIR, "sessions.json")

import auth                                             # noqa: E402

PASS, FAIL = 0, []


def check(label, cond, extra=None):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(label + ('' if extra is None else f'  [{extra}]'))


assert auth._SESSION_FILE.startswith(_DIR), auth._SESSION_FILE


def new(ttl, age=0):
    token = auth.generate_token()
    auth.SESSIONS[token] = {"login": "u@example.org", "tenant_id": "acme", "created": time.time() - age, "ttl": ttl}
    auth._save()
    return token


def lasts(token):
    """Seconds the note of this token is still kept."""
    notes = auth._read_revoked()
    at = notes.get(auth.session_key(token), notes.get(token))
    return None if at is None else at + auth._REVOKED_KEEP_S - time.time()


short, long_ = new(auth.SESSION_TTL_DEFAULT), new(auth.SESSION_TTL_REMEMBER)
auth.logout(short)
auth.logout(long_)
slack = 3600
check('an ended short session is noted for no longer than it could have lived',
      auth.SESSION_TTL_DEFAULT <= lasts(short) <= auth.SESSION_TTL_DEFAULT + slack + 5, lasts(short))
check('a long one for its whole life', auth.SESSION_TTL_REMEMBER <= lasts(long_) <= auth._REVOKED_KEEP_S + 5, lasts(long_))
check('both stay signed out', auth.get_session(short) is None and auth.get_session(long_) is None)
notes = auth._read_revoked()
check('no form of an ended key is kept longer', max(notes.values()) + auth._REVOKED_KEEP_S - time.time()
      <= auth.SESSION_TTL_REMEMBER + slack + 5 and len(notes) >= 2, len(notes))
unknown = auth.generate_token()
auth._save(removed={unknown})
check('a key with no entry keeps the full time', lasts(unknown) > auth.SESSION_TTL_REMEMBER, lasts(unknown))
first = new(auth.SESSION_TTL_DEFAULT, age=100)
for _ in range(auth.SESSION_CAP_PER_LOGIN):
    new(auth.SESSION_TTL_DEFAULT)
auth.prune_login_sessions("u@example.org", "acme")
check('a session pushed out by the cap too', lasts(first) is not None and lasts(first) <= auth.SESSION_TTL_DEFAULT + slack, lasts(first))

# ── the public demo login ───────────────────────────────────────────────────
from backend import public_demo, router_auth, tenant_context, tenant_manager   # noqa: E402

tenant_context.tenant_id_from_host = lambda host, include_inactive=False: "acme"
tenant_manager.record_login = lambda *a, **kw: None
router_auth.log_auth = lambda *a, **kw: None
public_demo.is_demo_login = lambda t, login: login.lower() == "demo@example.org"
SEEN = []
router_auth.tenant_login = lambda u, p, remember=False, tenant_id=None: (
    SEEN.append(remember) or ("tok", "acme", False, None))


class Req:
    def __init__(self, ip):
        self.headers = {"host": "acme.example.test", "x-forwarded-for": ip}
        self.client = type("C", (), {"host": "10.0.0.7"})()
        self.cookies = {}
        self.url = type("U", (), {"scheme": "https"})()


def sign_in(login, ip="9.9.9.9"):
    return router_auth.login(Req(ip), username=login, password="p", remember="on").status_code


codes = [sign_in("demo@example.org") for _ in range(70)]
check('the demo login is paced per address', codes[:60] == [200] * 60 and codes[60:] == [429] * 10, codes.count(200))
check('another visitor is not held', sign_in("demo@example.org", "8.8.8.8") == 200)
check('a demo session is never a long one', not any(SEEN), SEEN[:3])
SEEN.clear()
check('everybody else signs in as before', all(sign_in("boss@example.org") == 200 for _ in range(70)) and all(SEEN))

print(f'{PASS} passed, {len(FAIL)} failed')
for f in FAIL:
    print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
