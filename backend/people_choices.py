# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/people_choices.py
"""Who is offered as a NEW choice in a people field (T2517)."""
from .tenant_users import list_tenant_users


def without_deleted(tenant_id, rows, logins):
    """T2517: the rows minus people deleted in Workspace > Users. Their Baserow account
    stays (it is the author of what they wrote), so it used to be offered as a new
    choice for ever. Names already standing in cells come with the rows, not from here.

    Left out only when it is certain: the account has a panel login, that login is no
    longer a user, and no user carries the same name (a changed e-mail address keeps
    the old account until the person writes something). An unreadable user list
    ([] from list_tenant_users) hides nobody."""
    live = list_tenant_users(tenant_id)
    if not live:
        return rows
    emails = {u["email"] for u in live}
    names = {(u["name"] or "").strip().lower() for u in live}
    return [r for r in rows if "@" not in (logins.get(r[0]) or "")
            or logins[r[0]].strip().lower() in emails
            or ((r[1] or "") + " " + (r[2] or "")).strip().lower() in names]
