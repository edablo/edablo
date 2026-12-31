# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/public_demo.py -- T2386: the PUBLIC demo tenant (open-source launch).

WHAT IT IS. One tenant whose sign-in is printed on its own login page, so that
anybody on the internet can click through EDABLO on made-up data. Everybody shares
ONE account, and that sentence is the whole threat model: whatever one visitor can
do to the account or send out of it, every other visitor suffers or causes.

THE SWITCH. A file `PUBLIC_DEMO.json` in the tenant's data root:
    {"login": "demo@demo.edablo.example", "password": "<shown on the login page>"}
written by backend/scripts/seed_demo_public.py and by nothing else. It is honoured
ONLY for a tenant id starting with `demo-` -- a client tenant cannot be turned
into a public one by a stray file, because the id is the registry's, not the file's.

WHAT IT CHANGES (each call site names this module):
  * login page   GET /api/auth/demo-login answers the credentials for THIS host
  * sign-in      the per-ACCOUNT brake is off for the demo login: its password is
                 public, so five wrong guesses by one visitor would lock out all of
                 them. The per-ADDRESS brake stays.
  * the account  password change, 2FA setup, avatar, logout-everywhere are refused
                 for the shared login -- each would take the demo away from others
  * mail         no mail leaves the tenant (notifications, automation email,
                 password reset): rows are editable by anyone, so an address in
                 them is anyone's choice of recipient
  * buttons      n8n webhook buttons and silent URL buttons are refused
  * AI           off (require_ai answers 403) -- no spend on anonymous traffic
  * maps         no Google imagery (screen or print) and only the free geocoder,
                 whatever key the server has (T2461)
  * uploads      capped at UPLOAD_MAX_MB per file
  * banner       /me carries `public_demo: true`, the frontend shows the banner
Webhooks, automations, API tokens, users and the designer are owner-only, and the
demo login is not an owner, so they need no extra switch here.
"""

import json
import os

from fastapi import HTTPException

from . import tenant_paths as tp
from .limits import RateLimiter   # T2691

FILE = "PUBLIC_DEMO.json"
UPLOAD_MAX_MB = 5
UPLOAD_MAX_BYTES = UPLOAD_MAX_MB * 1024 * 1024


def config(tenant_id):
    """{login, password} for a public demo tenant, else None. Never raises."""
    tid = str(tenant_id or "").strip().lower()
    if not tid.startswith("demo-"):
        return None
    path = os.path.join(tp.tenant_data_root(tid), FILE)
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        print(f"[public_demo] unreadable {path}: {exc}", flush=True)
        return None
    login = str(data.get("login") or "").strip().lower()
    if not login:
        return None
    return {"login": login, "password": str(data.get("password") or "")}


def _unreadable(tenant_id):
    """T2464: the switch is there and will not read (or names no login). Then nobody
    knows the shared login, but the tenant IS the public one: the limits stay on."""
    tid = str(tenant_id or "").strip().lower()
    return (tid.startswith("demo-") and os.path.exists(os.path.join(tp.tenant_data_root(tid), FILE))
            and config(tid) is None)


def is_public(tenant_id):
    return config(tenant_id) is not None or _unreadable(tenant_id)


# T2691: sign-ins to the shared demo login from one address in ten minutes.
_SIGN_INS = RateLimiter("demo sign-in", 60, 600)


SESSIONS_KEPT = 500     # one login shared by all visitors: the usual 20 would sign them out


def take_sign_in(address):
    from .attempt_guard import address_group
    return _SIGN_INS.take(address_group(address)) >= 0


def is_demo_login(tenant_id, login):
    cfg = config(tenant_id)
    return bool(cfg) and str(login or "").strip().lower() == cfg["login"]


def _ctx_login(current):
    return ((current or {}).get("session") or {}).get("login") or ""


def is_demo_account(current):
    """Any account counts while the switch will not read. is_demo_login does not: it
    lifts the sign-in brake, so there "unknown" has to mean no."""
    tid = (current or {}).get("tenant_id")
    return is_demo_login(tid, _ctx_login(current)) or _unreadable(tid)


def refuse_for_demo_account(current, what):
    """403 when the caller is the shared demo login. `what` completes the sentence."""
    if is_demo_account(current):
        raise HTTPException(403, f"The public demo account cannot {what}.")


def refuse_outbound(current):
    """403 for a webhook/URL a button would call from a public demo tenant."""
    if is_public((current or {}).get("tenant_id")):
        raise HTTPException(403, "The public demo does not call outside services.")


def mail_blocked(tenant_id):
    """True = do not send. Logged, so a silent drop is still visible in the journal."""
    if is_public(tenant_id):
        print(f"[public_demo] mail suppressed for tenant {tenant_id!r}", flush=True)
        return True
    return False


def upload_cap(tenant_id, default_bytes):
    return min(default_bytes, UPLOAD_MAX_BYTES) if is_public(tenant_id) else default_bytes
