# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2563 -- the mail to the person who asked for a copy: it is ready, or it failed.

Only a copy made by hand. The daily one is fetched by a program, and a mail every day is
one nobody reads (copy_daily has the reminder for when the program stops coming).
The mail links to the page and never to the file: the copy holds the whole company, so
downloading it takes a signed-in owner.
"""
from __future__ import annotations

from .observability.swallow import swallow


def address_for(tenant_id, login):
    """Where a mail about a copy asked for by `login` goes. "" = nowhere: no mail set up on
    this installation, a public demo, or an account that is gone. The page asks this too,
    so that it never promises a mail that will not come."""
    from . import mailer, public_demo
    from .tenant_manager import get_tenant_user
    login = (login or "").strip()
    if not mailer.looks_like_email(login) or not mailer.configured() or public_demo.is_public(tenant_id):
        return ""
    return login if (get_tenant_user(login, tenant_id) or {}).get("active") else ""


def _size(n):
    n = int(n or 0)
    return "%.1f GB" % (n / 1024 ** 3) if n >= 1024 ** 3 else "%.1f MB" % (n / 1024 ** 2)


def words(company, keep_days, *, error=None, summary=None, size=0):
    """(subject, title, lead, button) of the mail."""
    whose = " of %s" % company if company else ""
    if error is not None:
        return ("edablo: your copy could not be made", "Your copy could not be made",
                "The copy%s that you asked for was not finished. %s Your data in edablo is not affected."
                % (whose, error.strip()), "Open My copy")
    s = summary or {}
    return ("edablo: your copy is ready", "Your copy is ready",
            "The copy%s is ready to download: %s tables, %s rows, %s attachments, %s. "
            "The server keeps it for %d days, or until you make a newer one. "
            "To open it you need your key file, edablo-key-….txt."
            % (whose, s.get("tables", 0), s.get("rows", 0), s.get("attachments", 0), _size(size), keep_days),
            "Download the copy")


def tell(tenant_id, login, *, error=None, summary=None, size=0):
    """Send it. Never raises: the copy is what it is, whatever the mail server does."""
    try:
        to = address_for(tenant_id, login)
        if not to:
            return False
        from . import mailer
        from .copy_store import KEEP_DAYS
        from .tenant_manager import get_tenant
        company = mailer._one_line((get_tenant(tenant_id) or {}).get("name"))
        subject, title, lead, button = words(company, KEEP_DAYS, error=error, summary=summary, size=size)
        base = mailer.panel_base_url(tenant_id)
        if not base:
            return mailer.send_email(to, subject, text=lead + "\n\nOpen Workspace > My copy in edablo.")
        url = base + "/panel/workspace/my-copy"
        return mailer.send_email(to, subject, text="%s\n\n%s: %s" % (lead, button, url),
                                 html=mailer._wrap(title, lead, url, button,
                                                   foot="The link opens edablo and works only for an owner who is signed in."))
    except Exception as e:  # noqa: BLE001 -- see the docstring
        swallow("copy_mail.tell", tenant=tenant_id, reason=type(e).__name__)
        return False
