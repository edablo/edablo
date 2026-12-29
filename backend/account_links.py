# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2679 -- what is stored under an account's e-mail address: personal tokens and
assistant chats. An address can be given to another account later, so these have to
follow the account, not the address.

Each call is best effort and says so in the log: the change to the account itself is
already decided. `started` runs again before every new account, for leftovers.
"""
from . import ai_chat, automation_key_rotation, personal_tokens
from .observability.swallow import swallow


def _login(email):
    return (email or "").strip().lower()


def _by(current):
    return _login((current.get("session") or {}).get("login")) or "panel"


def _try(where, tenant_id, fn, *args):
    try:
        fn(tenant_id, *args)
    except Exception:
        swallow(where, tenant=tenant_id)


def tokens_left(tenant_id, email):
    """For the answer of an action that ends sessions: tokens are not sessions and
    stay, so the screen says how many."""
    n = personal_tokens.active_count(tenant_id, _login(email))
    return {"api_tokens": n} if n else {}


def after_sign_out(current, tenant_id, email, revoke_tokens):
    """The token part of that answer. T2703: ticked, they are revoked in the same step.
    The sessions are over by now, so a failure is told, not raised."""
    if revoke_tokens is not True:
        return tokens_left(tenant_id, email)
    try:
        return {"api_tokens_revoked": personal_tokens.revoke_all(tenant_id, _login(email), _by(current))}
    except Exception:
        swallow("account_links.after_sign_out", tenant=tenant_id)
        return {"api_tokens_revoke_failed": True}


def started(current, tenant_id, email):
    """A new account under `email` starts with nothing. Also the end of an account."""
    _try("account_links.tokens", tenant_id, personal_tokens.revoke_all, _login(email), _by(current))
    _try("account_links.chats", tenant_id, ai_chat.forget_actor, _login(email))


ended = started


def renamed(current, tenant_id, old, new):
    """The tokens end (they stopped working with the old address already); the chats move."""
    for email in (old, new):
        _try("account_links.tokens", tenant_id, personal_tokens.revoke_all, _login(email), _by(current))
    _try("account_links.chats", tenant_id, ai_chat.move_actor, _login(old), _login(new))
    _try("account_links.keys", tenant_id, automation_key_rotation.move_keys, _login(old), _login(new))


def lost_building(current, email):
    """T2703: `email` may no longer build -- new keys for their "Send email" steps.
    For the answer: the automations the owner still has to publish."""
    tenant_id = current.get("tenant_id")
    try:
        if not automation_key_rotation.keys_of(tenant_id, _login(email)):
            return {}
        from .baserow_admin import _br_j
        from .router_automations import _resolve
        from .automation_table_guard import refuse_machine_workflow
        names = automation_key_rotation.rotate(_br_j, tenant_id, _resolve(tenant_id)["app_id"], _login(email),
                                               _by(current), refuse_machine_workflow)
        return {"automationsToPublish": names} if names else {}
    except Exception:
        swallow("account_links.keys", tenant=tenant_id)
        return {"automationKeysNotRenewed": True}
